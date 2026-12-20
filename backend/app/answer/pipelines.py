"""Single-shot answering pipelines. A searches text blocks only; B searches all types."""

from __future__ import annotations

import time

from pydantic import ValidationError
from sqlmodel import Session, select

from app.answer.schema import Citation, LLMAnswer, QueryResponse, TraceStep, Usage
from app.config import Settings
from app.db import EvidenceBlock, Page, QueryLog
from app.llm.client import LLMClient, MalformedResponseError
from app.llm.prompts import ANSWER_SYSTEM, EvidenceItem, build_answer_prompt
from app.retrieval.hybrid import retrieve

NOT_FOUND_TEXT = "Not found in this document."
PIPELINE_TYPES: dict[str, list[str]] = {
    "A": ["text"],
    "B": ["text", "table", "chart"],
}
SNIPPET_CHARS = 280


class PipelineNotAvailable(ValueError):
    pass


def _load_blocks(session: Session, ids: list[str]) -> list[EvidenceBlock]:
    if not ids:
        return []
    rows = session.exec(select(EvidenceBlock).where(EvidenceBlock.id.in_(ids))).all()  # type: ignore[attr-defined]
    by_id = {r.id: r for r in rows}
    return [by_id[i] for i in ids if i in by_id]


def _page_sizes(session: Session, document_id: str) -> dict[int, list[float]]:
    rows = session.exec(select(Page).where(Page.document_id == document_id)).all()
    return {p.page_no: [p.width_pt, p.height_pt] for p in rows}


def run_single_shot(
    session: Session,
    settings: Settings,
    llm: LLMClient,
    document_id: str,
    question: str,
    pipeline: str,
    offline: bool = False,
    log: bool = True,
) -> QueryResponse:
    """Answer in one LLM call. `offline` allows cache hits only; `log` writes a QueryLog row."""
    if pipeline not in PIPELINE_TYPES:
        raise PipelineNotAvailable(f"Pipeline {pipeline} is not built yet.")
    started = time.perf_counter()
    trace: list[TraceStep] = []

    t0 = time.perf_counter()
    result = retrieve(session, settings, document_id, question, PIPELINE_TYPES[pipeline])
    blocks = _load_blocks(session, result.ids)
    trace.append(
        TraceStep(
            step="retrieve",
            input=question,
            ms=int((time.perf_counter() - t0) * 1000),
            detail={"ids": result.ids, "vector": result.vector_ids[:8], "bm25": result.bm25_ids[:8]},
        )
    )

    evidence = [EvidenceItem(i + 1, b.page_no, b.type, b.text) for i, b in enumerate(blocks)]
    response = llm.answer(ANSWER_SYSTEM, build_answer_prompt(question, evidence), offline=offline)
    trace.append(
        TraceStep(
            step="answer", ms=response.latency_ms, detail={"model": response.model, "cached": response.cached}
        )
    )
    try:
        parsed = LLMAnswer.model_validate_json(response.text)
    except ValidationError as exc:
        raise MalformedResponseError("The model's JSON did not match the answer schema.") from exc

    warnings: list[str] = []
    sizes = _page_sizes(session, document_id)
    citations: list[Citation] = []
    seen: set[int] = set()
    if not parsed.not_found:
        for n in parsed.citations:
            if n in seen:
                continue
            seen.add(n)
            if not 1 <= n <= len(blocks):
                warnings.append(f"The answer cites evidence [{n}], which does not exist.")
                continue
            block = blocks[n - 1]
            citations.append(
                Citation(
                    n=n,
                    evidence_id=block.id,
                    page=block.page_no,
                    type=block.type,
                    bboxes=block.bboxes,
                    page_size=sizes.get(block.page_no, [0.0, 0.0]),
                    snippet=block.text[:SNIPPET_CHARS],
                )
            )
        if not citations:
            warnings.append("The answer has no valid citations.")

    answer_text = NOT_FOUND_TEXT if parsed.not_found else parsed.answer
    latency_ms = int((time.perf_counter() - started) * 1000)
    out = QueryResponse(
        answer=answer_text,
        not_found=parsed.not_found,
        citations=citations,
        verified=not warnings,
        warnings=warnings,
        trace=trace,
        usage=Usage(
            latency_ms=latency_ms,
            input_tokens=response.input_tokens,
            output_tokens=response.output_tokens,
            cost_usd=response.cost_usd,
            model=f"{response.provider}:{response.model}",
            cached=response.cached,
        ),
        retrieved_ids=result.ids,
    )
    if not log:
        return out
    session.add(
        QueryLog(
            document_id=document_id,
            question=question,
            pipeline=pipeline,
            answer_json=out.model_dump(),
            latency_ms=latency_ms,
            input_tokens=response.input_tokens,
            output_tokens=response.output_tokens,
            cost_usd=response.cost_usd,
            verified=out.verified,
        )
    )
    session.commit()
    return out
