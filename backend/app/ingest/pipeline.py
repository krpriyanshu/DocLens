"""Background ingestion: parse → chunk → store → embed → index."""

from __future__ import annotations

import logging

from sqlmodel import Session, delete

from app.config import get_settings
from app.db import DocStatus, Document, EvidenceBlock, Page, get_engine
from app.ingest.chunk import chunk_pages
from app.ingest.parse import parse_pdf
from app.retrieval import bm25, vector
from app.retrieval.embed import get_embedder

log = logging.getLogger(__name__)
EMBED_BATCH = 32


def _set(session: Session, doc: Document, **fields: object) -> None:
    for name, value in fields.items():
        setattr(doc, name, value)
    session.add(doc)
    session.commit()
    session.refresh(doc)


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


def _run(session: Session, doc: Document) -> None:
    settings = get_settings()
    path = settings.pdf_dir / f"{doc.id}.pdf"

    _set(session, doc, status=DocStatus.PARSING, progress=0.05, error=None)
    pages = parse_pdf(path)

    # Re-ingestion starts clean.
    session.exec(delete(Page).where(Page.document_id == doc.id))  # type: ignore[arg-type]
    session.exec(delete(EvidenceBlock).where(EvidenceBlock.document_id == doc.id))  # type: ignore[arg-type]
    vector.delete_document(doc.id)
    bm25.invalidate(doc.id)

    for page in pages:
        session.add(
            Page(document_id=doc.id, page_no=page.page_no, width_pt=page.width, height_pt=page.height)
        )

    chunks = chunk_pages(pages, settings.chunk_min_tokens, settings.chunk_max_tokens)
    blocks: list[EvidenceBlock] = []
    per_page: dict[int, int] = {}
    for seq, chunk in enumerate(chunks):
        n = per_page.get(chunk.page_no, 0) + 1
        per_page[chunk.page_no] = n
        blocks.append(
            EvidenceBlock(
                id=f"{doc.id}-p{chunk.page_no}-b{n}",
                document_id=doc.id,
                page_no=chunk.page_no,
                seq=seq,
                type="text",
                text=chunk.text,
                bboxes=[list(b) for b in chunk.bboxes],
            )
        )
    session.add_all(blocks)
    session.commit()
    _set(session, doc, status=DocStatus.INDEXING, progress=0.3, num_pages=len(pages))

    embedder = get_embedder()
    total = max(1, len(blocks))
    for start in range(0, len(blocks), EMBED_BATCH):
        batch = blocks[start : start + EMBED_BATCH]
        vectors = embedder.embed_documents([b.text for b in batch])
        vector.add_blocks(
            ids=[b.id for b in batch],
            embeddings=vectors,
            metadatas=[{"document_id": doc.id, "type": b.type, "page_no": b.page_no} for b in batch],
        )
        done = min(len(blocks), start + EMBED_BATCH)
        _set(session, doc, progress=round(0.3 + 0.7 * done / total, 3))

    bm25.invalidate(doc.id)
    _set(session, doc, status=DocStatus.READY, progress=1.0)
    log.info("ingested %s: %d pages, %d blocks", doc.id, len(pages), len(blocks))
