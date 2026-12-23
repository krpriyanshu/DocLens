"""Phase 3 acceptance in miniature: a second, offline run makes zero API calls and writes identical files."""

import json
from pathlib import Path

from fastapi.testclient import TestClient
from sqlmodel import Session

from app.db import get_engine
from app.llm.client import LLMClient
from app.main import app
from eval.run import run_benchmark
from tests.conftest import FakeProvider, ok_json

QUESTIONS = [
    {"id": "t1", "document": "fixture", "type": "text", "question": "Why did operating margin decline?",
     "gold_answer": "Raw material costs rose.", "gold_number": None, "gold_pages": [1]},
    {"id": "u1", "document": "fixture", "type": "unanswerable", "question": "What is the CEO's shareholding in another company?",
     "gold_answer": "Not found", "gold_number": None, "gold_pages": []},
]  # fmt: skip
ANSWER = {
    "answer": "Raw material costs rose sharply [1].",
    "citations": [1],
    "numbers_used": [],
    "not_found": False,
}


def test_second_offline_run_is_free_and_identical(isolated, text_pdf: Path, tmp_path: Path) -> None:
    with text_pdf.open("rb") as fh:
        doc_id = (
            TestClient(app)
            .post("/api/documents", files={"file": ("r.pdf", fh, "application/pdf")})
            .json()["id"]
        )
    provider = FakeProvider(default=ok_json(ANSWER))
    out = tmp_path / "out"

    def run(offline: bool) -> tuple[LLMClient, bytes, bytes]:
        llm = LLMClient(isolated, providers={"fake": provider})
        with Session(get_engine()) as session:
            rows, (json_path, md_path) = run_benchmark(
                session,
                llm,
                QUESTIONS,
                {"fixture": doc_id},
                ["A", "B", "agent"],
                offline,
                100,
                [],
                out,
                out / "RESULTS.md",
            )
        assert all(r["error"] is None for r in rows)
        return llm, json_path.read_bytes(), md_path.read_bytes()

    first_llm, first_json, first_md = run(offline=False)
    assert first_llm.api_calls >= 1
    calls_before = len(provider.calls)
    second_llm, second_json, second_md = run(offline=True)
    assert second_llm.api_calls == 0 and len(provider.calls) == calls_before
    assert (second_json, second_md) == (first_json, first_md)

    results = json.loads(first_json)
    b = results["pipelines"]["B"]
    assert b["unanswerable"]["not_found_accuracy"]["k"] == 0  # the fake answered it: counted as a miss
    assert b["text"]["ungraded"] == 1  # text answers wait for a hand grade
    assert results["verifier_ablation"]["B"]["flagged"] == 0
    assert results["pipelines"]["agent"]["text"]["questions"] == 1
    assert set(results["retrieval_ablation"]) == {"vector", "bm25", "hybrid"}


def test_missing_cache_offline_marks_rows_not_run(isolated, text_pdf: Path, tmp_path: Path) -> None:
    with text_pdf.open("rb") as fh:
        doc_id = (
            TestClient(app)
            .post("/api/documents", files={"file": ("r.pdf", fh, "application/pdf")})
            .json()["id"]
        )
    llm = LLMClient(isolated, providers={"fake": FakeProvider(default=ok_json(ANSWER))})
    with Session(get_engine()) as session:
        rows, _ = run_benchmark(
            session, llm, QUESTIONS, {"fixture": doc_id}, ["A"], True, 100, [], tmp_path, tmp_path / "R.md"
        )
    assert llm.api_calls == 0
    assert all("OfflineCacheMissError" in r["error"] for r in rows)
