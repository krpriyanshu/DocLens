"""The committed demo set: right reports, complete, and nothing private in it."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3

import numpy as np
import pytest

from app.answer.schema import QueryResponse
from scripts.ingest_demo import DEMO_DIR, PDF_DIR

DOCUMENTS = json.loads((DEMO_DIR.parent / "eval" / "documents.json").read_text(encoding="utf-8"))
PRIVATE = re.compile(rb"[A-Z]:\\+Users|/c/Users|AIza[\w-]{20}|gsk_\w{20}", re.IGNORECASE)


@pytest.fixture
def db(tmp_path):
    copy = tmp_path / "doclens.db"  # opening the original could leave WAL files next to it
    copy.write_bytes((DEMO_DIR / "doclens.db").read_bytes())
    conn = sqlite3.connect(copy)
    yield conn
    conn.close()


def test_only_the_benchmark_reports_and_their_exact_pdfs(db) -> None:
    rows = db.execute("select id, sha256, status, is_demo from document").fetchall()
    assert {r[1] for r in rows} == {d["sha256"] for d in DOCUMENTS.values()}
    for doc_id, sha, status, is_demo in rows:
        assert (status, is_demo) == ("ready", 1)
        assert hashlib.sha256((PDF_DIR / f"{doc_id}.pdf").read_bytes()).hexdigest() == sha
    assert len(list(PDF_DIR.glob("*"))) == len(rows)


def test_nothing_private_is_shipped(db) -> None:
    assert db.execute("select count(*) from querylog").fetchone() == (0,)
    assert db.execute("select count(*) from llmusage").fetchone() == (0,)
    for path in DEMO_DIR.iterdir():
        if path.is_file():
            assert not PRIVATE.search(path.read_bytes()), path.name


def test_every_block_has_a_vector(db) -> None:
    blocks = db.execute("select id, document_id, type from evidenceblock").fetchall()
    with np.load(DEMO_DIR / "vectors.npz", allow_pickle=False) as data:
        stored = zip(data["ids"].tolist(), data["document_ids"].tolist(), data["types"].tolist(), strict=True)
        assert sorted(blocks) == sorted(stored)
        assert np.allclose(np.linalg.norm(data["vectors"], axis=1), 1, atol=1e-4)


def test_example_answers_cite_blocks_in_the_demo(db) -> None:
    known = {r[0] for r in db.execute("select id from evidenceblock")}
    answers = json.loads((DEMO_DIR / "answers.json").read_text(encoding="utf-8"))
    assert set(answers) == {r[0] for r in db.execute("select id from document")}
    for examples in answers.values():
        for example in examples:
            assert example["kind"] in {"text", "table", "chart", "multi_hop", "unanswerable", "injection"}
            assert set(example["answers"]) == {"A", "B", "agent"}
            for reply in map(QueryResponse.model_validate, example["answers"].values()):
                assert reply.usage.cached and (reply.citations or reply.not_found)
                assert {c.evidence_id for c in reply.citations} <= known
