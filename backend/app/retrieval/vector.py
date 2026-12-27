"""Chroma vector store (persistent, embedded; one folder on disk)."""

from __future__ import annotations

import threading
from typing import Any

import numpy as np

from app.config import get_settings
from app.retrieval import static_vectors

COLLECTION = "evidence"

_client: Any = None
_lock = threading.Lock()


def _collection() -> Any:
    global _client
    with _lock:
        if _client is None:
            import chromadb
            from chromadb.config import Settings as ChromaSettings

            path = get_settings().chroma_dir
            path.mkdir(parents=True, exist_ok=True)
            _client = chromadb.PersistentClient(
                path=str(path), settings=ChromaSettings(anonymized_telemetry=False)
            )
        # Vectors are L2-normalised, so L2 ranking equals cosine ranking.
        return _client.get_or_create_collection(COLLECTION, embedding_function=None)


def reset_client() -> None:
    global _client
    with _lock:
        _client = None


def add_blocks(ids: list[str], embeddings: list[list[float]], metadatas: list[dict[str, Any]]) -> None:
    if ids:
        _collection().upsert(ids=ids, embeddings=embeddings, metadatas=metadatas)


def delete_document(document_id: str) -> None:
    _collection().delete(where={"document_id": document_id})


def get_blocks(document_id: str, types: list[str]) -> tuple[list[str], Any]:
    """Ids and stored embeddings of one document's blocks of the given types."""
    found = _collection().get(
        where={"$and": [{"document_id": document_id}, {"type": {"$in": types}}]},
        include=["embeddings"],
    )
    return found["ids"], found["embeddings"]


def search(document_id: str, query_embedding: list[float], types: list[str], k: int) -> list[str]:
    """Return block ids ranked by exact vector similarity, ties broken by id.

    Chroma's own query is approximate (HNSW) and can return different blocks in different
    processes. A document has a few thousand blocks at most, so every one is scored instead.
    """
    settings = get_settings()
    if settings.static_vectors:
        path = settings.data_path / static_vectors.VECTORS_FILE
        ids, vectors = static_vectors.select(path, document_id, types)
    else:
        ids, vectors = get_blocks(document_id, types)
    if not ids:
        return []
    diff = np.asarray(vectors, dtype=np.float32) - np.asarray(query_embedding, dtype=np.float32)
    distances = np.round((diff**2).sum(axis=1), 6)
    ranked = sorted(range(len(ids)), key=lambda i: (distances[i], ids[i]))
    return [ids[i] for i in ranked[:k]]
