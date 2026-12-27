"""Read-only vector file for the public demo: the same exact search without loading Chroma."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import numpy as np

VECTORS_FILE = "vectors.npz"


def save(path: Path, ids: list[str], document_ids: list[str], types: list[str], vectors: np.ndarray) -> None:
    np.savez_compressed(
        path,
        ids=np.array(ids, dtype=np.str_),
        document_ids=np.array(document_ids, dtype=np.str_),
        types=np.array(types, dtype=np.str_),
        vectors=np.asarray(vectors, dtype=np.float32),
    )


@lru_cache(maxsize=1)
def _load(path: Path) -> dict[str, np.ndarray]:
    with np.load(path, allow_pickle=False) as data:
        return {name: data[name] for name in data.files}


def select(path: Path, document_id: str, types: list[str]) -> tuple[list[str], np.ndarray]:
    """Ids and vectors of one document's blocks of the given types."""
    data = _load(path)
    mask = (data["document_ids"] == document_id) & np.isin(data["types"], types)
    return data["ids"][mask].tolist(), data["vectors"][mask]
