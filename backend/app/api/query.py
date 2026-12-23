"""POST /api/query: ask a question about one document."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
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

router = APIRouter(prefix="/api", tags=["query"])


@router.post("/query", response_model=QueryResponse)
def query(
    req: QueryRequest,
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
    llm: LLMClient = Depends(get_llm),
) -> QueryResponse:
    doc = session.get(Document, req.document_id)
    if doc is None:
        raise HTTPException(404, "Document not found.")
    if doc.status != DocStatus.READY:
        raise HTTPException(409, f"The document is not ready yet (status: {doc.status}).")
    try:
        if req.pipeline == "agent":
            return run_agent(session, settings, llm, doc.id, req.question)
        return run_single_shot(session, settings, llm, doc.id, req.question, req.pipeline)
    except PipelineNotAvailable as exc:
        raise HTTPException(400, str(exc)) from exc
    except (QuotaExhaustedError, OfflineCacheMissError) as exc:
        raise HTTPException(503, str(exc)) from exc
    except (TruncatedResponseError, MalformedResponseError) as exc:
        raise HTTPException(502, str(exc)) from exc
    except LLMError as exc:
        raise HTTPException(502, str(exc)) from exc
