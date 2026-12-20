"""Upload → status → query round trip, with the LLM mocked."""

from pathlib import Path

from fastapi.testclient import TestClient

from app.llm.client import LLMClient, get_llm
from app.main import app
from tests.conftest import CHART_FIGURE, FakeProvider, ok_json


def _client_with_fake_llm(settings, answer: dict) -> tuple[TestClient, FakeProvider]:
    provider = FakeProvider(default=ok_json(answer))
    llm = LLMClient(settings, providers={"fake": provider})
    app.dependency_overrides[get_llm] = lambda: llm
    return TestClient(app), provider


def _upload(client: TestClient, pdf: Path) -> str:
    with pdf.open("rb") as fh:
        resp = client.post("/api/documents", files={"file": ("Annual_Report.pdf", fh, "application/pdf")})
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def test_upload_status_query_round_trip(isolated, text_pdf: Path) -> None:
    answer = {
        "answer": "Operating margin declined because raw material costs rose sharply [1].",
        "citations": [1],
        "numbers_used": [],
        "not_found": False,
    }
    client, provider = _client_with_fake_llm(isolated, answer)
    try:
        doc_id = _upload(client, text_pdf)

        status = client.get(f"/api/documents/{doc_id}").json()
        assert status["status"] == "ready", status
        assert status["progress"] == 1.0

        listed = client.get("/api/documents").json()
        assert listed[0]["id"] == doc_id and listed[0]["num_pages"] == 2
        assert listed[0]["title"] == "Annual Report"

        pdf = client.get(f"/api/documents/{doc_id}/file")
        assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF-")

        resp = client.post(
            "/api/query",
            json={"document_id": doc_id, "question": "Why did operating margin decline?", "pipeline": "A"},
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["not_found"] is False and body["verified"] is True
        citation = body["citations"][0]
        assert citation["n"] == 1
        assert citation["page_size"] == [595.0, 842.0]
        assert citation["evidence_id"].startswith(f"{doc_id}-p")
        assert all(len(box) == 4 for box in citation["bboxes"])
        # the evidence sent to the model was the retrieved text, quoted as data
        assert '<evidence n="1"' in provider.calls[0]["prompt"]
        assert body["usage"]["model"] == "fake:m1"
    finally:
        app.dependency_overrides.clear()


def test_invented_citation_is_flagged(isolated, text_pdf: Path) -> None:
    answer = {"answer": "Something [9].", "citations": [9], "numbers_used": [], "not_found": False}
    client, _ = _client_with_fake_llm(isolated, answer)
    try:
        doc_id = _upload(client, text_pdf)
        body = client.post(
            "/api/query", json={"document_id": doc_id, "question": "What about dividends?", "pipeline": "A"}
        ).json()
        assert body["verified"] is False
        assert any("[9]" in w for w in body["warnings"])
    finally:
        app.dependency_overrides.clear()


def test_not_found_answer_has_no_citations(isolated, text_pdf: Path) -> None:
    answer = {"answer": "irrelevant", "citations": [1], "numbers_used": [], "not_found": True}
    client, _ = _client_with_fake_llm(isolated, answer)
    try:
        doc_id = _upload(client, text_pdf)
        body = client.post(
            "/api/query", json={"document_id": doc_id, "question": "What is the CEO's shoe size?"}
        ).json()
        assert body["answer"] == "Not found in this document."
        assert body["citations"] == []
    finally:
        app.dependency_overrides.clear()


def test_rejects_scanned_and_non_pdf(isolated, scanned_pdf: Path, tmp_path: Path) -> None:
    client = TestClient(app)
    with scanned_pdf.open("rb") as fh:
        resp = client.post("/api/documents", files={"file": ("scan.pdf", fh, "application/pdf")})
    assert resp.status_code == 400 and "scanned" in resp.json()["detail"]

    resp = client.post("/api/documents", files={"file": ("x.pdf", b"GIF89a....", "application/pdf")})
    assert resp.status_code == 400 and "not a PDF" in resp.json()["detail"]


def test_pipeline_b_cites_a_chart_and_a_does_not_see_it(isolated, multimodal_pdf: Path, monkeypatch) -> None:
    from app.ingest import pipeline

    vision = FakeProvider(default=ok_json({"figures": [CHART_FIGURE]}))
    monkeypatch.setattr(pipeline, "get_llm", lambda: LLMClient(isolated, providers={"fake": vision}))
    answer = {
        "answer": "Financial services is largest at 150 crore [1].",
        "citations": [1],
        "numbers_used": ["150"],
        "not_found": False,
    }
    client, provider = _client_with_fake_llm(isolated, answer)
    try:
        doc_id = _upload(client, multimodal_pdf)
        status = client.get(f"/api/documents/{doc_id}").json()
        assert status["status"] == "ready", status
        assert status["evidence"]["table"] == 1 and status["evidence"]["chart"] == 1
        assert status["evidence"]["charts_pending"] == 0
        assert len(vision.calls) == 1  # one chart region on one page; the photo and quote were filtered out

        question = "Which segment has the largest revenue in the bar chart by segment?"
        body = client.post(
            "/api/query", json={"document_id": doc_id, "question": question, "pipeline": "B"}
        ).json()
        types = {i.split("-p1-")[1][0] for i in body["retrieved_ids"] if "-p1-" in i}
        assert {"b", "t", "c"} <= types  # text, table and chart blocks are all searchable in B
        chart_prompt = provider.calls[-1]["prompt"]
        assert 'type="chart"' in chart_prompt and "Revenue by segment" in chart_prompt

        client.post("/api/query", json={"document_id": doc_id, "question": question, "pipeline": "A"})
        assert 'type="chart"' not in provider.calls[-1]["prompt"]
        assert 'type="table"' not in provider.calls[-1]["prompt"]
    finally:
        app.dependency_overrides.clear()


def test_health(isolated) -> None:
    assert TestClient(app).get("/api/health").json()["ok"] is True


def test_eval_results_endpoint(isolated, tmp_path: Path, monkeypatch) -> None:
    from app.api import eval as eval_api

    monkeypatch.setattr(eval_api, "RESULTS_PATH", tmp_path / "results.json")
    client = TestClient(app)
    assert client.get("/api/eval/results").status_code == 404
    (tmp_path / "results.json").write_text('{"pipelines": {"A": {}}}', encoding="utf-8")
    assert client.get("/api/eval/results").json() == {"pipelines": {"A": {}}}
