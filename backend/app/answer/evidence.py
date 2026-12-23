"""Evidence blocks <-> citations, and the query log. Shared by the pipelines and the agent."""

from __future__ import annotations

from sqlmodel import Session, select

from app.answer.schema import Citation, QueryResponse
from app.db import EvidenceBlock, Page, QueryLog

SNIPPET_CHARS = 280


def load_blocks(session: Session, ids: list[str]) -> list[EvidenceBlock]:
    """Blocks in the order of `ids`; unknown ids are skipped."""
    if not ids:
        return []
    rows = session.exec(select(EvidenceBlock).where(EvidenceBlock.id.in_(ids))).all()  # type: ignore[attr-defined]
    by_id = {r.id: r for r in rows}
    return [by_id[i] for i in ids if i in by_id]


def build_citations(
    session: Session, document_id: str, cited: list[int], blocks: dict[int, EvidenceBlock]
) -> list[Citation]:
    """Citations for the evidence numbers that exist, in order, without duplicates."""
    pages = session.exec(select(Page).where(Page.document_id == document_id)).all()
    sizes = {p.page_no: [p.width_pt, p.height_pt] for p in pages}
    return [
        Citation(
            n=n,
            evidence_id=blocks[n].id,
            page=blocks[n].page_no,
            type=blocks[n].type,
            bboxes=blocks[n].bboxes,
            page_size=sizes.get(blocks[n].page_no, [0.0, 0.0]),
            snippet=blocks[n].text[:SNIPPET_CHARS],
        )
        for n in dict.fromkeys(cited)
        if n in blocks
    ]


def log_query(session: Session, document_id: str, question: str, pipeline: str, out: QueryResponse) -> None:
    session.add(
        QueryLog(
            document_id=document_id,
            question=question,
            pipeline=pipeline,
            answer_json=out.model_dump(),
            latency_ms=out.usage.latency_ms,
            input_tokens=out.usage.input_tokens,
            output_tokens=out.usage.output_tokens,
            cost_usd=out.usage.cost_usd,
            verified=out.verified,
        )
    )
    session.commit()
