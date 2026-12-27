"""The demo's vector file must rank exactly like Chroma."""

from __future__ import annotations

import numpy as np

from app.config import get_settings
from app.retrieval import static_vectors, vector


def test_static_file_ranks_like_chroma(isolated, monkeypatch) -> None:
    rng = np.random.default_rng(3)
    vecs = rng.normal(size=(200, 16)).astype(np.float32)
    vecs[150:] = vecs[:50]  # ties
    vecs /= np.linalg.norm(vecs, axis=1, keepdims=True)
    ids = [f"b{i:03d}" for i in range(200)]
    docs = ["d1" if i % 3 else "d2" for i in range(200)]
    types = [["text", "table", "chart"][i % 3 if i % 2 else 0] for i in range(200)]
    metas = [{"document_id": d, "type": t} for d, t in zip(docs, types, strict=True)]
    vector.add_blocks(ids, vecs.tolist(), metas)
    queries = [
        (d, t, vecs[i].tolist()) for i, d in enumerate(("d1", "d2")) for t in (["text"], ["text", "table"])
    ]
    from_chroma = [vector.search(d, q, t, 20) for d, t, q in queries]

    isolated.data_path.mkdir(parents=True, exist_ok=True)
    static_vectors.save(isolated.data_path / static_vectors.VECTORS_FILE, ids, docs, types, vecs)
    monkeypatch.setenv("STATIC_VECTORS", "1")
    get_settings.cache_clear()
    monkeypatch.setattr(vector, "_collection", lambda: (_ for _ in ()).throw(AssertionError("Chroma used")))

    assert all(from_chroma)
    assert [vector.search(d, q, t, 20) for d, t, q in queries] == from_chroma
    assert vector.search("missing", vecs[0].tolist(), ["text"], 5) == []
