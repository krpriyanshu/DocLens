"""Background ingestion: parse pages (text, tables, charts) → describe charts → index."""

from __future__ import annotations

import logging
import shutil

import pymupdf
from sqlmodel import Session, delete

from app.config import Settings, get_settings
from app.db import DocStatus, Document, EvidenceBlock, Page, Visual, get_engine
from app.ingest.chunk import chunk_page
from app.ingest.describe import describe_pending
from app.ingest.index import index_blocks
from app.ingest.parse import parse_page
from app.ingest.visuals import (
    VisualSettings,
    detect_charts,
    detect_tables,
    page_heading,
    render_crop,
    repeated_image_xrefs,
)
from app.llm.client import get_llm
from app.retrieval import bm25, vector

log = logging.getLogger(__name__)
PARSE_END, DESCRIBE_END = 0.45, 0.55


def _set(session: Session, doc: Document, **fields: object) -> None:
    for name, value in fields.items():
        setattr(doc, name, value)
    session.add(doc)
    session.commit()
    session.refresh(doc)


def visual_settings(settings: Settings) -> VisualSettings:
    return VisualSettings(
        max_colors=settings.chart_max_colors,
        max_text_coverage=settings.chart_max_text_coverage,
        max_image_coverage=settings.chart_max_image_coverage,
    )


def ingest_document(document_id: str) -> None:
    """Run the whole ingestion for one document; never raises (errors go to the row)."""
    with Session(get_engine()) as session:
        doc = session.get(Document, document_id)
        if doc is None:
            log.error("ingest: document %s not found", document_id)
            return
        try:
            _run(session, doc)
        except Exception as exc:  # report every failure on the document itself
            log.exception("ingest failed for %s", document_id)
            session.rollback()
            doc = session.get(Document, document_id)
            if doc is not None:
                _set(session, doc, status=DocStatus.FAILED, error=str(exc)[:500])


def _clear(session: Session, settings: Settings, doc_id: str) -> None:
    """Re-ingestion starts clean (cached LLM calls make it cheap)."""
    for table in (Page, EvidenceBlock, Visual):
        session.exec(delete(table).where(table.document_id == doc_id))  # type: ignore[arg-type]
    session.commit()
    vector.delete_document(doc_id)
    bm25.invalidate(doc_id)
    shutil.rmtree(settings.crop_dir / doc_id, ignore_errors=True)


def _run(session: Session, doc: Document) -> None:
    settings = get_settings()
    cfg = visual_settings(settings)
    _set(session, doc, status=DocStatus.PARSING, progress=0.02, error=None)
    _clear(session, settings, doc.id)
    crop_dir = settings.crop_dir / doc.id
    crop_dir.mkdir(parents=True, exist_ok=True)

    blocks: list[EvidenceBlock] = []
    headings: dict[int, str] = {}
    with pymupdf.open(settings.pdf_dir / f"{doc.id}.pdf") as pdf:
        skip_xrefs = repeated_image_xrefs(pdf, cfg.repeated_image_pages)
        for page in pdf:
            page_no = page.number + 1
            parsed = parse_page(page, page_no)
            session.add(
                Page(document_id=doc.id, page_no=page_no, width_pt=parsed.width, height_pt=parsed.height)
            )

            for n, chunk in enumerate(
                chunk_page(parsed, settings.chunk_min_tokens, settings.chunk_max_tokens), 1
            ):
                blocks.append(
                    EvidenceBlock(
                        id=f"{doc.id}-p{page_no}-b{n}",
                        document_id=doc.id,
                        page_no=page_no,
                        seq=len(blocks),
                        type="text",
                        text=chunk.text,
                        bboxes=[list(b) for b in chunk.bboxes],
                    )
                )

            tables = detect_tables(page, page_no, settings.chunk_max_tokens)
            n = 0
            for table in tables:
                for text, bbox in table.parts:
                    n += 1
                    blocks.append(
                        EvidenceBlock(
                            id=f"{doc.id}-p{page_no}-t{n}",
                            document_id=doc.id,
                            page_no=page_no,
                            seq=len(blocks),
                            type="table",
                            text=text,
                            bboxes=[list(bbox)],
                        )
                    )

            charts = detect_charts(page, page_no, [t.bbox for t in tables], skip_xrefs, cfg)
            if charts:
                headings[page_no] = page_heading(page)
            for n, chart in enumerate(charts, 1):
                visual_id = f"{doc.id}-p{page_no}-c{n}"
                crop_path = crop_dir / f"{visual_id}.png"
                crop_path.write_bytes(render_crop(page, chart.bbox, settings.vision_dpi))
                session.add(
                    Visual(
                        id=visual_id,
                        document_id=doc.id,
                        page_no=page_no,
                        source=chart.source,
                        bbox=list(chart.bbox),
                        context=chart.context,
                        crop_path=str(crop_path),
                    )
                )
            if page_no % 10 == 0:
                _set(session, doc, progress=round(0.02 + (PARSE_END - 0.02) * page_no / pdf.page_count, 3))
        num_pages = pdf.page_count

    session.add_all(blocks)
    session.commit()
    _set(session, doc, status=DocStatus.DESCRIBING, progress=PARSE_END, num_pages=num_pages)

    if settings.vision_model_list:
        report = describe_pending(
            session,
            get_llm(),
            doc.id,
            headings,
            settings.vision_max_calls_per_run,
            settings.vision_regions_per_call,
        )
        blocks += report.new_blocks
        log.info(
            "describe %s: %d live + %d cached calls, %d described, %d skipped, %d failed, %d pending %s",
            doc.id,
            report.live_calls,
            report.cached_calls,
            report.described,
            report.skipped,
            report.failed,
            report.pending,
            report.stopped,
        )

    _set(session, doc, status=DocStatus.INDEXING, progress=DESCRIBE_END)
    index_blocks(
        doc.id,
        blocks,
        lambda f: _set(session, doc, progress=round(DESCRIBE_END + (1 - DESCRIBE_END) * f, 3)),
    )
    _set(session, doc, status=DocStatus.READY, progress=1.0)
    log.info("ingested %s: %d pages, %d blocks", doc.id, num_pages, len(blocks))
