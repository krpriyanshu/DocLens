"""Public demo: live-question limits, saved answers and refused uploads."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from app.config import get_settings
from app.db import Document, EvidenceBlock, Page, get_engine
from app.llm.client import LLMClient, get_llm
from app.main import create_app
from app.public import LiveLimitError, LiveQuestionLimiter, _load_answers, get_limiter
from tests.conftest import FakeProvider, ok_json

ANSWER = {"answer": "Not found in this document.", "citations": [], "numbers_used": [], "not_found": True}


@pytest.fixture
def public(isolated, monkeypatch):
    for name, value in {
        "PUBLIC_MODE": "1",
        "PUBLIC_LIVE_QUESTIONS_PER_DAY": "3",
        "PUBLIC_LIVE_QUESTIONS_PER_IP": "2",
        "CLIENT_IP_HEADER": "x-visitor",
        "ALLOWED_ORIGINS": "https://demo.example",
    }.items():
        monkeypatch.setenv(name, value)
    for cached in (get_settings, get_limiter, _load_answers):
        cached.cache_clear()
    settings = get_settings()
    settings.ensure_dirs()
    with Session(get_engine()) as s:
        s.add(Document(id="d1", title="R", filename="r.pdf", sha256="x", num_pages=1, status="ready"))
        s.add(Page(document_id="d1", page_no=1, width_pt=595, height_pt=842))
        s.add(EvidenceBlock(id="d1-p1-b1", document_id="d1", page_no=1, text="Revenue was 100 crore."))
        s.commit()
    provider = FakeProvider(default=ok_json(ANSWER))
    app = create_app()
    app.dependency_overrides[get_llm] = lambda: LLMClient(settings, providers={"fake": provider})
    yield TestClient(app), provider, settings
    for cached in (get_limiter, _load_answers):
        cached.cache_clear()


def _ask(client: TestClient, question: str, visitor: str = "v1", pipeline: str = "B"):
    body = {"document_id": "d1", "question": question, "pipeline": pipeline}
    return client.post("/api/query", json=body, headers={"x-visitor": visitor})


def test_limits_per_visitor_and_in_total(public) -> None:
    client, provider, _ = public
    assert [_ask(client, f"question {i}?").status_code for i in range(3)] == [200, 200, 429]
    assert _ask(client, "question a?", "v2").status_code == 200
    blocked = _ask(client, "question b?", "v3")  # a new visitor, but the day's total is used
    assert blocked.status_code == 429 and "today's 3 live questions" in blocked.json()["detail"]
    assert len(provider.calls) == 3


def test_cached_answers_do_not_count(public) -> None:
    client, provider, _ = public
    assert [_ask(client, "same question?").status_code for _ in range(5)] == [200] * 5
    assert len(provider.calls) == 1
    assert _ask(client, "another question?").status_code == 200


def test_questions_no_model_could_answer_do_not_count(public) -> None:
    client, _, settings = public
    settings.llm_offline = True
    assert [_ask(client, f"question {i}?").status_code for i in range(4)] == [503] * 4


def test_example_questions_use_saved_answers(public) -> None:
    client, provider, settings = public
    saved = {
        "answer": "100 crore [1].", "not_found": False, "citations": [], "verified": True,
        "usage": {"latency_ms": 5, "cached": True},
    }  # fmt: skip
    (settings.data_path / "answers.json").write_text(
        json.dumps({"d1": [{"question": "What was revenue?", "kind": "text", "answers": {"B": saved}}]}),
        encoding="utf-8",
    )
    assert client.get("/api/documents/d1/examples").json() == [
        {"question": "What was revenue?", "kind": "text"}
    ]
    for _ in range(5):
        assert _ask(client, " what was  Revenue? ").json()["answer"] == "100 crore [1]."
    assert provider.calls == []
    assert _ask(client, "What was revenue?", pipeline="A").json()["not_found"]  # not saved: live
    assert len(provider.calls) == 1


def test_uploads_are_refused_with_cors_headers(public) -> None:
    client, _, _ = public
    origin = {"Origin": "https://demo.example"}
    for path in ("/api/documents", "/api/documents/", "/api/documents/d1/reingest"):
        resp = client.post(path, files={"file": ("a.pdf", b"%PDF-1.7", "application/pdf")}, headers=origin)
        assert resp.status_code == 403
        assert resp.headers["access-control-allow-origin"] == "https://demo.example"
    other = client.get("/api/health", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in other.headers
    assert other.json()["limits"]["live_questions"] == 2


def test_limits_reset_on_a_new_day(monkeypatch) -> None:
    limiter = LiveQuestionLimiter(total=1, per_visitor=1, timezone="America/Los_Angeles")
    monkeypatch.setattr(limiter, "today", lambda: "2026-12-27")
    day = limiter.reserve("v")
    with pytest.raises(LiveLimitError):
        limiter.reserve("w")
    monkeypatch.setattr(limiter, "today", lambda: "2026-12-28")
    limiter.reserve("w")
    limiter.release("v", day)  # yesterday's question must not free one of today's
    with pytest.raises(LiveLimitError):
        limiter.reserve("w")
