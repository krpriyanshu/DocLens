"""Describe chart regions still pending (e.g. after the daily quota ran out) and index them.

Usage (from backend/, server may keep running):
    python -m scripts.describe_pending --doc DOC_ID [--max-calls 20] [--retry-failed]
"""

from __future__ import annotations

import argparse

import pymupdf
from sqlmodel import Session, select

from app.config import get_settings
from app.db import EvidenceBlock, Visual, VisualStatus, get_engine
from app.ingest.describe import describe_pending
from app.ingest.index import index_blocks
from app.ingest.visuals import page_heading
from app.llm.client import get_llm


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--doc", required=True)
    parser.add_argument("--max-calls", type=int, default=None)
    parser.add_argument("--retry-failed", action="store_true")
    args = parser.parse_args()
    settings = get_settings()

    with Session(get_engine()) as session:
        if args.retry_failed:
            for v in session.exec(
                select(Visual).where(Visual.document_id == args.doc, Visual.status == VisualStatus.FAILED)
            ).all():
                v.status, v.error = VisualStatus.PENDING, None
                session.add(v)
            session.commit()
        pages = {
            v.page_no
            for v in session.exec(
                select(Visual).where(Visual.document_id == args.doc, Visual.status == VisualStatus.PENDING)
            ).all()
        }
        with pymupdf.open(settings.pdf_dir / f"{args.doc}.pdf") as pdf:
            headings = {p: page_heading(pdf[p - 1]) for p in pages}
        report = describe_pending(
            session,
            get_llm(),
            args.doc,
            headings,
            args.max_calls if args.max_calls is not None else settings.vision_max_calls_per_run,
            settings.vision_regions_per_call,
        )
        # Index every chart block of the document (an upsert), not only this run's: a run that
        # stopped after committing blocks but before indexing them is repaired by the next run.
        charts = session.exec(
            select(EvidenceBlock).where(EvidenceBlock.document_id == args.doc, EvidenceBlock.type == "chart")
        ).all()
        index_blocks(args.doc, list(charts))
    print(
        f"live calls {report.live_calls}, cached {report.cached_calls}; described {report.described}, "
        f"skipped {report.skipped}, failed {report.failed}, still pending {report.pending}"
        + (f" ({report.stopped})" if report.stopped else "")
    )
    print("Restart the backend (or wait for its BM25 cache to refresh) to search the new blocks.")


if __name__ == "__main__":
    main()
