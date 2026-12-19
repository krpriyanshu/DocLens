"""Phase 1 acceptance: run the 10 text questions through the live API and grade them.

Usage (from backend/, with the server running on :8000):
    python -m eval.phase1_check [--doc DOC_ID] [--pipeline A]

A question passes when
  1. the answer contains every `answer_must_contain` pattern,
  2. some citation is on a gold page, and
  3. every `evidence_regex` pattern matches the full text of some cited block
     (the highlight is on the right block).
Expected values come from the question file (checked by hand), never from the system.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import httpx
from sqlmodel import Session, select

from app.db import Document, EvidenceBlock, get_engine

HERE = Path(__file__).resolve().parent
QUESTIONS = HERE / "phase1_acceptance.jsonl"
RESULTS = HERE / "results" / "phase1_acceptance.json"


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def _find_doc(session: Session, doc_id: str | None) -> str:
    if doc_id:
        return doc_id
    for doc in session.exec(select(Document)).all():
        if "infosys" in doc.title.lower() and doc.status == "ready":
            return doc.id
    raise SystemExit("No ready Infosys document found; pass --doc.")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--doc")
    parser.add_argument("--pipeline", default="A")
    parser.add_argument("--api", default="http://localhost:8000")
    parser.add_argument("--questions", type=Path, default=QUESTIONS)
    parser.add_argument("--out", type=Path, default=RESULTS)
    args = parser.parse_args()

    questions = [
        json.loads(line) for line in args.questions.read_text(encoding="utf-8").splitlines() if line.strip()
    ]
    rows = []
    with Session(get_engine()) as session:
        doc_id = _find_doc(session, args.doc)
        for q in questions:
            resp = httpx.post(
                f"{args.api}/api/query",
                json={"document_id": doc_id, "question": q["question"], "pipeline": args.pipeline},
                timeout=180,
            )
            if resp.status_code != 200:
                rows.append({"id": q["id"], "error": resp.json().get("detail", resp.text)})
                print(f"{q['id']}  ERROR {resp.status_code}: {rows[-1]['error'][:120]}")
                continue
            body = resp.json()
            answer = _norm(body["answer"])
            gold_pages = set(q["gold_pages"])
            cited_ids = [c["evidence_id"] for c in body["citations"]]
            blocks = {
                b.id: b
                for b in session.exec(select(EvidenceBlock).where(EvidenceBlock.id.in_(cited_ids))).all()
            }  # type: ignore[attr-defined]
            # A string, or a list when a multi-part answer may draw each fact from a different block.
            patterns = q["evidence_regex"] if isinstance(q["evidence_regex"], list) else [q["evidence_regex"]]
            cited_texts = [_norm(blocks[i].text) for i in cited_ids if i in blocks]
            retrieved_pages = [int(i.split("-p")[1].split("-")[0]) for i in body["retrieved_ids"]]

            answer_ok = all(re.search(p, answer, re.I) for p in q["answer_must_contain"])
            page_ok = any(c["page"] in gold_pages for c in body["citations"])
            block_ok = all(any(re.search(p, t, re.I) for t in cited_texts) for p in patterns)
            recall_ok = any(p in gold_pages for p in retrieved_pages)
            passed = answer_ok and page_ok and block_ok
            rows.append(
                {
                    "id": q["id"],
                    "question": q["question"],
                    "answer": body["answer"],
                    "gold_answer": q["gold_answer"],
                    "cited_pages": [c["page"] for c in body["citations"]],
                    "cited_types": [c["type"] for c in body["citations"]],
                    "gold_pages": q["gold_pages"],
                    "retrieved_pages": retrieved_pages,
                    "answer_ok": answer_ok,
                    "page_ok": page_ok,
                    "block_ok": block_ok,
                    "retrieval_hit": recall_ok,
                    "passed": passed,
                    "usage": body["usage"],
                }
            )
            mark = "PASS" if passed else "FAIL"
            print(
                f"{q['id']}  {mark}  answer={'ok' if answer_ok else 'NO'} page={'ok' if page_ok else 'NO'} "
                f"block={'ok' if block_ok else 'NO'} retrieved={'ok' if recall_ok else 'NO'}  "
                f"cited p.{[c['page'] for c in body['citations']]} {[c['type'] for c in body['citations']]}  {body['usage']['model']}"
                f"{' (cached)' if body['usage']['cached'] else ''}"
            )

    passed = sum(1 for r in rows if r.get("passed"))
    print(f"\nPassed {passed}/{len(rows)}")
    args.out.parent.mkdir(exist_ok=True)
    args.out.write_text(
        json.dumps(
            {"document_id": doc_id, "pipeline": args.pipeline, "rows": rows}, indent=1, ensure_ascii=False
        ),
        encoding="utf-8",
    )
    print(f"Details: {args.out}")


if __name__ == "__main__":
    main()
