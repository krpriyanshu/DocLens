"""Hybrid retrieval: vector + BM25 merged with reciprocal rank fusion (RRF)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from sqlmodel import Session

from app.config import Settings
from app.retrieval import bm25, vector
from app.retrieval.embed import get_embedder

Mode = Literal["hybrid", "vector", "bm25"]


def rrf(ranked_lists: list[list[str]], k: int = 60) -> list[tuple[str, float]]:
    """Reciprocal rank fusion: score(d) = sum over lists of 1 / (k + rank), rank from 1.

    Ties are broken by first appearance, so the result is deterministic.
    """
    scores: dict[str, float] = {}
    first_seen: dict[str, int] = {}
    order = 0
    for ranked in ranked_lists:
        for rank, doc_id in enumerate(ranked, start=1):
            scores[doc_id] = scores.get(doc_id, 0.0) + 1.0 / (k + rank)
            if doc_id not in first_seen:
                first_seen[doc_id] = order
                order += 1
    return sorted(scores.items(), key=lambda item: (-item[1], first_seen[item[0]]))


@dataclass
class RetrievalResult:
    ids: list[str]
    vector_ids: list[str] = field(default_factory=list)
    bm25_ids: list[str] = field(default_factory=list)


def retrieve(
    session: Session,
    settings: Settings,
    document_id: str,
    question: str,
    types: list[str],
    mode: Mode = "hybrid",
    final_k: int | None = None,
) -> RetrievalResult:
    k = settings.retrieve_k
    keep = final_k or settings.final_k
    vector_ids: list[str] = []
    bm25_ids: list[str] = []
    if mode in ("hybrid", "vector"):
        query_vec = get_embedder().embed_query(question)
        vector_ids = vector.search(document_id, query_vec, types, k)
    if mode in ("hybrid", "bm25"):
        bm25_ids = bm25.get_index(session, document_id, types).search(question, k)
    if mode == "vector":
        merged = vector_ids
    elif mode == "bm25":
        merged = bm25_ids
    else:
        merged = [doc_id for doc_id, _ in rrf([vector_ids, bm25_ids], settings.rrf_k)]
    return RetrievalResult(ids=merged[:keep], vector_ids=vector_ids, bm25_ids=bm25_ids)
