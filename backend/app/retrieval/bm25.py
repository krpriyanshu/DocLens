"""Keyword search with BM25, built per document from SQLite and kept in memory."""

from __future__ import annotations

import re
import threading

from rank_bm25 import BM25Okapi
from sqlmodel import Session, select

from app.db import EvidenceBlock

_TOKEN = re.compile(r"[a-z0-9]+(?:[.,][0-9]+)*")


def tokenize(text: str) -> list[str]:
    """Lowercase words and numbers; '1,234.5' and 'FY24' stay single tokens."""
    return _TOKEN.findall(text.lower())


class Bm25Index:
    def __init__(self, ids: list[str], texts: list[str]) -> None:
        self.ids = ids
        corpus = [tokenize(t) or ["_empty_"] for t in texts]
        self._bm25 = BM25Okapi(corpus) if corpus else None

    def search(self, query: str, k: int) -> list[str]:
        terms = tokenize(query)
        if self._bm25 is None or not terms:
            return []
        scores = self._bm25.get_scores(terms)
        ranked = sorted(range(len(self.ids)), key=lambda i: scores[i], reverse=True)
        return [self.ids[i] for i in ranked[:k] if scores[i] > 0]


_cache: dict[tuple[str, tuple[str, ...]], Bm25Index] = {}
_lock = threading.Lock()


def get_index(session: Session, document_id: str, types: list[str]) -> Bm25Index:
    key = (document_id, tuple(sorted(types)))
    with _lock:
        if key not in _cache:
            rows = session.exec(
                select(EvidenceBlock)
                .where(EvidenceBlock.document_id == document_id)
                .where(EvidenceBlock.type.in_(types))  # type: ignore[attr-defined]
                .order_by(EvidenceBlock.seq)  # type: ignore[arg-type]
            ).all()
            _cache[key] = Bm25Index([r.id for r in rows], [r.text for r in rows])
        return _cache[key]


def invalidate(document_id: str | None = None) -> None:
    with _lock:
        for key in [k for k in _cache if document_id is None or k[0] == document_id]:
            del _cache[key]
