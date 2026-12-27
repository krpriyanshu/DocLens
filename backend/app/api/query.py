"""POST /api/query: ask a question about one document."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlmodel import Session

from app.agent.graph import run_agent
from app.answer.pipelines import PipelineNotAvailable, run_single_shot
from app.answer.schema import QueryRequest, QueryResponse
from app.config import Settings, get_settings
from app.db import DocStatus, Document, get_session
from app.llm.client import (
    LLMClient,
    LLMError,
    MalformedResponseError,
    OfflineCacheMissError,
    QuotaExhaustedError,
    TruncatedResponseError,
    get_llm,
)
from app.public import LiveLimitError, get_limiter, saved_answer, visitor_of

router = APIRouter(prefix="/api", tags=["query"])


@router.post("/query", response_model=QueryResponse)
def query(
    req: QueryRequest,
    request: Request,
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
    llm: LLMClient = Depends(get_llm),
) -> QueryResponse:
    doc = session.get(Document, req.document_id)
    if doc is None:
        raise HTTPException(404, "Document not found.")
    if doc.status != DocStatus.READY:
        raise HTTPException(409, f"The document is not ready yet (status: {doc.status}).")
    if not settings.public_mode:
        return _answer(req, session, settings, llm)

    if saved := saved_answer(settings, doc.id, req.question, req.pipeline):
        return saved
    limiter, visitor = get_limiter(), visitor_of(request, settings)
    try:
        day = limiter.reserve(visitor)
    except LiveLimitError as exc:
        raise HTTPException(429, str(exc)) from exc
    try:
        response = _answer(req, session, settings, llm)
    except HTTPException as exc:
        if exc.status_code in (400, 503):  # no live answer was possible
            limiter.release(visitor, day)
        raise
    if response.usage.cached:
        limiter.release(visitor, day)
    return response


def _answer(req: QueryRequest, session: Session, settings: Settings, llm: LLMClient) -> QueryResponse:
    """Run the chosen pipeline and turn its errors into HTTP errors."""
    try:
        if req.pipeline == "agent":
            return run_agent(session, settings, llm, req.document_id, req.question)
        return run_single_shot(session, settings, llm, req.document_id, req.question, req.pipeline)
    except PipelineNotAvailable as exc:
        raise HTTPException(400, str(exc)) from exc
    except (QuotaExhaustedError, OfflineCacheMissError) as exc:
        raise HTTPException(503, str(exc)) from exc
    except (TruncatedResponseError, MalformedResponseError) as exc:
        raise HTTPException(502, str(exc)) from exc
    except LLMError as exc:
        raise HTTPException(502, str(exc)) from exc
