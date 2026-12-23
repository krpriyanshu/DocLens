"""Vector search must be exact and repeatable, or cached benchmark answers stop replaying."""

from __future__ import annotations

import numpy as np

from app.retrieval import vector


def test_search_is_exact_filtered_and_breaks_ties_by_id(isolated):
    rng = np.random.default_rng(7)
    vecs = rng.normal(size=(300, 16)).astype(np.float32)
    vecs[200:] = vecs[:100]  # exact duplicates, so ties must be ordered by id
    vecs /= np.linalg.norm(vecs, axis=1, keepdims=True)
    ids = [f"b{i:03d}" for i in range(300)]
    metas = [
        {"document_id": "d1" if i % 3 else "d2", "type": "text" if i % 2 else "table"} for i in range(300)
    ]
    order = rng.permutation(300)  # insertion order must not matter
    vector.add_blocks([ids[i] for i in order], [vecs[i].tolist() for i in order], [metas[i] for i in order])

    query = vecs[5]
    allowed = [i for i in range(300) if metas[i] == {"document_id": "d1", "type": "text"}]
    dist = {i: round(float(((vecs[i] - query) ** 2).sum()), 5) for i in allowed}
    expected = [ids[i] for i in sorted(allowed, key=lambda i: (dist[i], ids[i]))][:20]

    assert vector.search("d1", query.tolist(), ["text"], 20) == expected


def test_search_unknown_document_is_empty(isolated):
    assert vector.search("missing", [0.0] * 16, ["text"], 5) == []
