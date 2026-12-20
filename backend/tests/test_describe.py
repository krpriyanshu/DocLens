import json
import sqlite3
from pathlib import Path

from sqlmodel import Session, select

from app.db import EvidenceBlock, Visual, VisualStatus, get_engine
from app.ingest.describe import describe_pending
from app.llm.client import LLMClient
from app.llm.providers import ProviderError
from tests.conftest import CHART_FIGURE, FakeProvider, ok_json

PHOTO = {"index": 2, "kind": "photo", "informative": False, "title": "Office", "summary": "", "values": []}


def _add_visuals(session: Session, tmp_path: Path, pages: list[int], per_page: int = 1) -> None:
    for page in pages:
        for n in range(1, per_page + 1):
            crop = tmp_path / f"p{page}c{n}.png"
            crop.write_bytes(f"png-{page}-{n}".encode())  # distinct bytes: distinct cache keys
            session.add(
                Visual(
                    id=f"dX-p{page}-c{n}",
                    document_id="dX",
                    page_no=page,
                    source="drawing",
                    bbox=[10, 20, 300, 200],
                    context="FS Retail Energy",
                    crop_path=str(crop),
                )
            )
    session.commit()


def _llm(settings, provider: FakeProvider) -> LLMClient:
    return LLMClient(settings, providers={"fake": provider}, sleep=lambda _s: None)


def test_one_call_per_page_batch_creates_chart_blocks_and_skips_photos(isolated, tmp_path: Path) -> None:
    provider = FakeProvider(default=ok_json({"figures": [CHART_FIGURE, PHOTO]}))
    with Session(get_engine()) as session:
        _add_visuals(session, tmp_path, pages=[5], per_page=2)
        report = describe_pending(session, _llm(isolated, provider), "dX", {5: "Board's report"}, 10, 6)

        assert len(provider.calls) == 1  # both regions of page 5 in one call
        assert "page 5" in provider.calls[0]["prompt"] and "Board's report" in provider.calls[0]["prompt"]
        assert (report.described, report.skipped, report.pending) == (1, 1, 0)

        block = session.get(EvidenceBlock, "dX-p5-c1")
        assert block is not None and block.type == "chart" and block.bboxes == [[10, 20, 300, 200]]
        assert "Revenue by segment" in block.text and "Retail: 110 crore" in block.text
        assert session.get(Visual, "dX-p5-c2").status == VisualStatus.SKIPPED
        assert session.get(EvidenceBlock, "dX-p5-c2") is None


def test_budget_leaves_rest_pending_and_cached_replays_are_free(isolated, tmp_path: Path) -> None:
    provider = FakeProvider(default=ok_json({"figures": [CHART_FIGURE]}))
    with Session(get_engine()) as session:
        _add_visuals(session, tmp_path, pages=[1, 2, 3])
        first = describe_pending(
            session, _llm(isolated, provider), "dX", {}, max_live_calls=1, regions_per_call=6
        )
        assert (first.live_calls, first.described, first.pending) == (1, 1, 2)
        assert "budget" in first.stopped

        second = describe_pending(
            session, _llm(isolated, provider), "dX", {}, max_live_calls=5, regions_per_call=6
        )
        assert (second.live_calls, second.described, second.pending) == (2, 2, 0)
        assert len(provider.calls) == 3

        # Re-describing the same crops (e.g. after re-ingestion) costs nothing.
        for v in session.exec(select(Visual)).all():
            v.status = VisualStatus.PENDING
            session.add(v)
        session.commit()
        third = describe_pending(
            session, _llm(isolated, provider), "dX", {}, max_live_calls=0, regions_per_call=6
        )
        assert (third.live_calls, third.cached_calls, third.described) == (0, 3, 3)
        assert len(provider.calls) == 3


def test_quota_exhausted_stops_and_keeps_regions_pending(isolated, tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(isolated, "llm_max_retries", 0)
    provider = FakeProvider(default=None, script=[ProviderError("quota", 429, True)])
    with Session(get_engine()) as session:
        _add_visuals(session, tmp_path, pages=[1, 2])
        report = describe_pending(
            session, _llm(isolated, provider), "dX", {}, max_live_calls=10, regions_per_call=6
        )
    assert report.described == 0 and report.pending == 2
    assert "limit" in report.stopped


def test_schema_mismatch_marks_batch_failed(isolated, tmp_path: Path) -> None:
    provider = FakeProvider(default=ok_json({"something_else": []}))
    with Session(get_engine()) as session:
        _add_visuals(session, tmp_path, pages=[1])
        report = describe_pending(session, _llm(isolated, provider), "dX", {}, 10, 6)
        assert report.failed == 1
        assert session.get(Visual, "dX-p1-c1").status == VisualStatus.FAILED


def test_vision_prompt_marks_region_text_as_data(isolated, tmp_path: Path) -> None:
    provider = FakeProvider(default=ok_json({"figures": [CHART_FIGURE]}))
    with Session(get_engine()) as session:
        _add_visuals(session, tmp_path, pages=[1])
        describe_pending(session, _llm(isolated, provider), "dX", {}, 10, 6)
    assert "Image 1 context from the page text" in provider.calls[0]["prompt"]
    assert json.loads(ok_json({"figures": []}).text) == {"figures": []}


class _LockCheckingProvider(FakeProvider):
    """Describes one batch, fails the next, then checks no write transaction is open during the third call."""

    def __init__(self, db_path: Path) -> None:
        super().__init__(
            script=[ok_json({"figures": [CHART_FIGURE]}), ProviderError("Request too large", 413, False)],
            default=ok_json({"figures": [CHART_FIGURE]}),
        )
        self.db_path = db_path

    def call(self, *args, **kwargs):
        if len(self.calls) == 2:  # third call: another connection must be able to write right away
            conn = sqlite3.connect(self.db_path, timeout=0.5)
            try:
                conn.execute("BEGIN IMMEDIATE")
                conn.rollback()
            finally:
                conn.close()
        return super().call(*args, **kwargs)


def test_failed_batch_is_committed_before_the_next_call(isolated, tmp_path: Path) -> None:
    provider = _LockCheckingProvider(isolated.db_path)
    with Session(get_engine()) as session:
        _add_visuals(session, tmp_path, pages=[1, 2, 3])
        report = describe_pending(session, _llm(isolated, provider), "dX", {}, 10, 3)
    assert (report.failed, report.described, len(provider.calls)) == (1, 2, 3)
