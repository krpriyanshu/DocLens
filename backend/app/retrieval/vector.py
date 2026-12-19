"""Chroma vector store (persistent, embedded; one folder on disk)."""

from __future__ import annotations

import threading
from typing import Any

from app.config import get_settings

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


def search(document_id: str, query_embedding: list[float], types: list[str], k: int) -> list[str]:
    """Return block ids ranked by vector similarity."""
    collection = _collection()
    result = collection.query(
        query_embeddings=[query_embedding],
        n_results=k,
        where={"$and": [{"document_id": document_id}, {"type": {"$in": types}}]},
    )
    ids = result.get("ids") or [[]]
    return list(ids[0])
