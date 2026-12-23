"""Single-shot answering pipelines. A searches text blocks only; B searches all types."""

from __future__ import annotations

import time

from pydantic import ValidationError
from sqlmodel import Session

from app.answer.evidence import build_citations, load_blocks, log_query
from app.answer.schema import LLMAnswer, QueryResponse, TraceStep, Usage
from app.config import Settings
from app.llm.client import LLMClient, LLMError, LLMResponse, MalformedResponseError
from app.llm.prompts import ANSWER_SYSTEM, EvidenceItem, build_answer_prompt
from app.retrieval.hybrid import retrieve
from app.verify.verifier import retry_note, verify_answer

NOT_FOUND_TEXT = "Not found in this document."
PIPELINE_TYPES: dict[str, list[str]] = {
    "A": ["text"],
    "B": ["text", "table", "chart"],
}


class PipelineNotAvailable(ValueError):
    pass


def total_usage(responses: list[LLMResponse], started: float) -> Usage:
    """Sum over the calls made for one question."""
    last = responses[-1]
    return Usage(
        latency_ms=int((time.perf_counter() - started) * 1000),
        input_tokens=sum(r.input_tokens for r in responses),
        output_tokens=sum(r.output_tokens for r in responses),
        cost_usd=round(sum(r.cost_usd for r in responses), 6),
        model=f"{last.provider}:{last.model}",
        cached=all(r.cached for r in responses),
    )


def _parse(response: LLMResponse) -> LLMAnswer:
    try:
        return LLMAnswer.model_validate_json(response.text)
    except ValidationError as exc:
        raise MalformedResponseError("The model's JSON did not match the answer schema.") from exc


def run_single_shot(
    session: Session,
    settings: Settings,
    llm: LLMClient,
    document_id: str,
    question: str,
    pipeline: str,
    offline: bool = False,
    log: bool = True,
    retry: bool = True,
    strict_retry: bool = False,
) -> QueryResponse:
    """Retrieve, answer, verify; one retry when the checks fail, then warnings.

    `offline` allows cache hits only; `log` writes a QueryLog row. A retry that cannot run
    (e.g. no quota) keeps the first answer and its warnings, unless `strict_retry` is set.
    """
    if pipeline not in PIPELINE_TYPES:
        raise PipelineNotAvailable(f"Pipeline {pipeline} is not built yet.")
    started = time.perf_counter()
    trace: list[TraceStep] = []

    t0 = time.perf_counter()
    result = retrieve(session, settings, document_id, question, PIPELINE_TYPES[pipeline])
    blocks = dict(enumerate(load_blocks(session, result.ids), start=1))
    trace.append(
        TraceStep(
            step="retrieve",
            input=question,
            ms=int((time.perf_counter() - t0) * 1000),
            detail={"ids": result.ids, "vector": result.vector_ids[:8], "bm25": result.bm25_ids[:8]},
        )
    )
    texts = {n: b.text for n, b in blocks.items()}
    prompt = build_answer_prompt(
        question, [EvidenceItem(n, b.page_no, b.type, b.text) for n, b in blocks.items()]
    )
    responses: list[LLMResponse] = []

    def ask(text: str) -> tuple[LLMAnswer, list[str]]:
        response = llm.answer(ANSWER_SYSTEM, text, offline=offline)
        parsed = _parse(response)
        problems = verify_answer(parsed.answer, parsed.not_found, parsed.citations, texts)
        responses.append(response)
        detail = {"model": response.model, "cached": response.cached, "problems": problems}
        trace.append(TraceStep(step="answer", ms=response.latency_ms, detail=detail))
        return parsed, problems

    parsed, problems = ask(prompt)
    if problems and retry:
        try:
            parsed, problems = ask(prompt + retry_note(problems))
        except LLMError:
            if strict_retry:
                raise

    if parsed.not_found:
        problems = []  # the fixed text below replaces whatever the model wrote
    out = QueryResponse(
        answer=NOT_FOUND_TEXT if parsed.not_found else parsed.answer,
        not_found=parsed.not_found,
        citations=[] if parsed.not_found else build_citations(session, document_id, parsed.citations, blocks),
        verified=not problems,
        warnings=problems,
        trace=trace,
        usage=total_usage(responses, started),
        retrieved_ids=result.ids,
    )
    if log:
        log_query(session, document_id, question, pipeline, out)
    return out
