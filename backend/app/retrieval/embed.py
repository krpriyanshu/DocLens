"""Local CPU embeddings (bge-small via fastembed). No API quota is spent here."""

from __future__ import annotations

import os
import threading
from typing import Any, Protocol

import numpy as np

from app.config import get_settings


class Embedder(Protocol):
    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


def _normalize(vectors: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return vectors / norms


class FastEmbedder:
    def __init__(self, model_name: str, query_prefix: str, cache_dir: str, low_memory: bool = False) -> None:
        os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
        from fastembed import TextEmbedding  # imported lazily: loads ONNX runtime

        options: dict[str, Any] = {"threads": 1, "enable_cpu_mem_arena": False} if low_memory else {}
        self._model = TextEmbedding(model_name=model_name, cache_dir=cache_dir, **options)
        self._prefix = query_prefix
        self._lock = threading.Lock()

    def _embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        with self._lock:
            vectors = np.array(list(self._model.embed(texts, batch_size=32)), dtype=np.float32)
        return _normalize(vectors).tolist()

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self._embed(texts)

    def embed_query(self, text: str) -> list[float]:
        return self._embed([self._prefix + text])[0]


_embedder: Embedder | None = None
_init_lock = threading.Lock()


def get_embedder() -> Embedder:
    global _embedder
    with _init_lock:
        if _embedder is None:
            settings = get_settings()
            settings.model_dir.mkdir(parents=True, exist_ok=True)
            _embedder = FastEmbedder(
                settings.embed_model,
                settings.embed_query_prefix,
                str(settings.model_dir),
                settings.embed_low_memory,
            )
    return _embedder


def set_embedder(embedder: Embedder | None) -> None:
    """Replace the embedder (tests use a small deterministic fake)."""
    global _embedder
    _embedder = embedder
