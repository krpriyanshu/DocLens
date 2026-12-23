"""The agent loop with a scripted model: tools, compute, verifier retry, limits, routing."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from app.agent.graph import STEP_LIMIT_WARNING, run_agent
from app.agent.router import route
from app.db import get_engine
from app.llm.client import LLMClient
from app.llm.providers import http_error
from app.main import app
from tests.conftest import FakeProvider, ok_json

# The fixture table (see conftest): Retail 80 -> 95. 95 - 80 = 15; 15 / 80 = 18.75%.
QUESTION = "How much did Retail revenue change from FY2025 to FY2026?"


def tools(*calls: dict) -> dict:
    return {"plan": "p", "actions": list(calls), "final": None}


def final(answer: str, citations: list[int], not_found: bool = False) -> dict:
    return {
        "plan": "",
        "actions": [],
        "final": {"answer": answer, "citations": citations, "not_found": not_found},
    }


@pytest.fixture
def doc_id(isolated, multimodal_pdf: Path) -> str:
    with multimodal_pdf.open("rb") as fh:
        resp = TestClient(app).post("/api/documents", files={"file": ("r.pdf", fh, "application/pdf")})
    return resp.json()["id"]


def ask(settings, doc_id: str, script: list[dict], question: str = QUESTION):
    provider = FakeProvider([ok_json(s) for s in script])
    llm = LLMClient(settings, providers={"fake": provider})
    with Session(get_engine()) as session:
        return run_agent(session, settings, llm, doc_id, question), provider


def table_number(settings, doc_id: str) -> int:
    """Evidence number of the table in the first search (it depends on ranking)."""
    out, _ = ask(settings, doc_id, [final("probe [1]", [1])], QUESTION + " (probe)")
    return next(i for i, b in enumerate(out.retrieved_ids, 1) if "-t" in b)


def growth(t: int) -> dict:
    return {"action": "compute", "expr": "b - a",
            "inputs": {"b": {"value": "95", "evidence": t}, "a": {"value": "80", "evidence": t}}}  # fmt: skip


def test_compute_then_answer(isolated, doc_id) -> None:
    t = table_number(isolated, doc_id)
    out, provider = ask(
        isolated, doc_id,
        [tools(growth(t)), tools({"action": "compute", "expr": "c1 / a * 100", "inputs": {"a": {"value": "80", "evidence": t}}}),
         final("Retail rose by 15, or 18.8%, from 80 to 95.", [])],
    )  # fmt: skip
    assert out.verified and out.warnings == []
    assert [(c.expr, c.result) for c in out.computations] == [("95 - 80", 15.0), ("15 / 80 * 100", 18.75)]
    assert [c.n for c in out.citations] == [t]  # the sources of computed numbers are cited for the reader
    assert "c1 = 95 - 80 = 15" in provider.calls[1]["prompt"]
    steps = [s.step for s in out.trace]
    assert steps == ["route", "search_document", "agent", "compute", "agent", "compute", "agent", "verify"]
    assert out.usage.input_tokens == 300  # all three calls are counted


def test_wrong_number_gets_one_retry_then_a_warning(isolated, doc_id) -> None:
    t = table_number(isolated, doc_id)
    wrong = final(f"Retail rose by 16 [{t}].", [t])
    fixed, provider = ask(
        isolated, doc_id, [tools(growth(t)), wrong, final(f"Retail rose by 15 [{t}].", [t])]
    )
    assert fixed.verified and "15" in fixed.answer
    assert "failed these checks" in provider.calls[2]["prompt"] and "16" in provider.calls[2]["prompt"]

    still_wrong, provider = ask(
        isolated, doc_id, [tools(growth(t)), wrong, final(f"It rose by 17 [{t}].", [t])], QUESTION + " Again?"
    )
    assert not still_wrong.verified and "17" in still_wrong.warnings[0]
    assert len(provider.calls) == 3  # exactly one retry


def test_retry_may_compute_what_the_model_skipped(isolated, doc_id) -> None:
    t = table_number(isolated, doc_id)
    out, provider = ask(
        isolated, doc_id,
        [final(f"Retail rose by 15 [{t}].", [t]), tools(growth(t)), final(f"Retail rose by 15 [{t}].", [t])],
    )  # fmt: skip
    assert out.verified and [c.result for c in out.computations] == [15.0]
    assert "2 replies left" in provider.calls[1]["prompt"] and "last reply" in provider.calls[2]["prompt"]


def test_search_adds_evidence_and_bad_calls_are_explained(isolated, doc_id) -> None:
    out, provider = ask(
        isolated, doc_id,
        [tools({"action": "compute", "expr": "a * 2", "inputs": {"a": {"value": "777", "evidence": 1}}}),
         tools({"action": "teleport"}),
         tools({"action": "search_document", "query": "employee headcount"}, {"action": "get_evidence", "evidence": [1]}),
         final("", [], not_found=True)],
    )  # fmt: skip
    assert "777 does not appear in evidence [1]" in provider.calls[1]["prompt"]
    assert "did not match the format" in provider.calls[2]["prompt"]
    assert "[1] shown in full" in provider.calls[3]["prompt"]
    assert out.not_found and out.answer == "Not found in this document." and out.citations == []


def test_empty_reply_costs_a_step_and_replays_offline(isolated, doc_id) -> None:
    rejected = http_error("groq", 400, "json_validate_failed")
    one = isolated.model_copy(update={"answer_models": "fake:m1", "llm_max_retries": 1})
    script = [rejected, rejected, ok_json(final("Prices improved [1].", [1]))]
    provider = FakeProvider(script)

    def run(offline: bool):
        llm = LLMClient(one, providers={"fake": provider}, sleep=lambda s: None)
        with Session(get_engine()) as session:
            return run_agent(session, one, llm, doc_id, QUESTION, offline=offline)

    live = run(offline=False)
    assert live.answer == "Prices improved [1]." and "Your reply was empty" in provider.calls[2]["prompt"]
    assert run(offline=True).answer == live.answer and len(provider.calls) == 3


def test_step_limit(isolated, doc_id) -> None:
    script = [tools({"action": "search_document", "query": f"query {i}"}) for i in range(10)]
    out, provider = ask(isolated, doc_id, script)
    assert len(provider.calls) == isolated.agent_max_steps == 6
    assert "last reply" in provider.calls[5]["prompt"] and "last reply" not in provider.calls[4]["prompt"]
    assert out.not_found and out.warnings == [STEP_LIMIT_WARNING] and not out.verified


def test_simple_question_goes_to_pipeline_b(isolated, doc_id) -> None:
    single = {"answer": "It grew strongly [1].", "citations": [1], "numbers_used": [], "not_found": False}
    out, provider = ask(isolated, doc_id, [single], "What drove volumes in the domestic segment?")
    assert [s.step for s in out.trace] == ["route", "retrieve", "answer"] and len(provider.calls) == 1


def test_evidence_budget_shortens_old_blocks(isolated, doc_id, monkeypatch) -> None:
    small = isolated.model_copy(update={"agent_evidence_chars": 200})
    _, provider = ask(small, doc_id, [final("x [1]", [1])])
    assert "[shortened; get_evidence" in provider.calls[0]["prompt"]


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("How much did operating costs rise between 2021 and 2024?", "agent"),
        ("By what percentage did exports fall last year?", "agent"),
        ("What is the ratio of debt to equity?", "agent"),
        ("Compare the two largest segments.", "agent"),
        ("How much did profit grow, and what reasons does management give?", "agent"),
        ("Why did operating margin decline?", "agent"),
        ("Who is the statutory auditor?", "single"),
        ("What was total revenue in fiscal 2026?", "single"),
        ("How many plants does the company have?", "single"),
    ],
)
def test_router(question: str, expected: str) -> None:
    assert route(question) == expected


def test_agent_through_the_api(isolated, doc_id) -> None:
    from app.llm.client import get_llm

    t = table_number(isolated, doc_id)
    provider = FakeProvider([ok_json(tools(growth(t))), ok_json(final(f"Up 15 [{t}].", [t]))])
    app.dependency_overrides[get_llm] = lambda: LLMClient(isolated, providers={"fake": provider})
    try:
        client = TestClient(app)
        body = {"document_id": doc_id, "question": QUESTION, "pipeline": "agent"}
        out = client.post("/api/query", json=body).json()
        assert out["computations"] == [{"expr": "95 - 80", "result": 15.0, "evidence": [t]}]
        assert client.post("/api/query", json=body | {"pipeline": "C"}).status_code == 400
    finally:
        app.dependency_overrides.clear()
