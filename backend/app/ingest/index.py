"""Embed evidence blocks into Chroma and refresh the BM25 cache."""

from __future__ import annotations

from collections.abc import Callable

from app.db import EvidenceBlock
from app.retrieval import bm25, vector
from app.retrieval.embed import get_embedder

EMBED_BATCH = 32


def index_blocks(
    document_id: str,
    blocks: list[EvidenceBlock],
    on_progress: Callable[[float], None] | None = None,
) -> None:
    embedder = get_embedder()
    total = max(1, len(blocks))
    for start in range(0, len(blocks), EMBED_BATCH):
        batch = blocks[start : start + EMBED_BATCH]
        vector.add_blocks(
            ids=[b.id for b in batch],
            embeddings=embedder.embed_documents([b.text for b in batch]),
            metadatas=[{"document_id": document_id, "type": b.type, "page_no": b.page_no} for b in batch],
        )
        if on_progress:
            on_progress(min(len(blocks), start + EMBED_BATCH) / total)
    bm25.invalidate(document_id)
