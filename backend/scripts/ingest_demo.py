"""Build the public demo set from the reports already ingested on this laptop.

    python -m scripts.ingest_demo

Writes backend/demo/ (doclens.db, vectors.npz, answers.json) and the PDFs into
frontend/public/reports/. It makes no LLM calls: example answers are cached benchmark replies,
and the build stops unless the agent's answer to each one was graded correct.
"""

from __future__ import annotations

import json
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
from sqlmodel import Session, SQLModel, create_engine, select

from app.agent.graph import run_agent
from app.answer.pipelines import PIPELINE_TYPES, run_single_shot
from app.config import BACKEND_DIR, Settings, get_settings
from app.db import Document, EvidenceBlock, Page, Visual, get_engine
from app.llm.client import LLMClient
from app.public import ANSWERS_FILE
from app.retrieval import static_vectors, vector
from eval.run import BENCHMARK, DOCUMENTS, RESULTS_DIR, load_jsonl, resolve_documents

DEMO_DIR = BACKEND_DIR / "demo"
PDF_DIR = BACKEND_DIR.parent / "frontend" / "public" / "reports"
BUILT_AT = datetime(2026, 12, 27, tzinfo=UTC)
EXAMPLES = BACKEND_DIR / "eval" / "demo_examples.json"


def copy_rows(source: Session, target_path: Path, titles: dict[str, str]) -> None:
    """Copy the demo documents only: no question log, no usage counts, no laptop paths."""
    target_path.unlink(missing_ok=True)
    engine = create_engine(f"sqlite:///{target_path.as_posix()}")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as target:
        for position, (doc_id, title) in enumerate(titles.items()):
            doc = source.get(Document, doc_id)
            assert doc is not None and doc.status == "ready"
            created = BUILT_AT - timedelta(minutes=position)  # the app lists newest first
            target.add(
                Document(**{**doc.model_dump(), "title": title, "is_demo": True, "created_at": created})
            )
            for table, changes in (
                (Page, {"image_path": None}),
                (EvidenceBlock, {"crop_path": None}),
                (Visual, {"crop_path": "", "error": None}),
            ):
                for row in source.exec(select(table).where(table.document_id == doc_id)):  # type: ignore[attr-defined]
                    target.add(table(**{**row.model_dump(), **changes}))
        target.commit()
    engine.dispose()


def copy_vectors(target_path: Path, doc_ids: list[str]) -> int:
    ids, documents, types, vectors = [], [], [], []
    for doc_id in doc_ids:
        for kind in PIPELINE_TYPES["B"]:
            block_ids, embeddings = vector.get_blocks(doc_id, [kind])
            for block_id, embedding in sorted(zip(block_ids, embeddings, strict=True), key=lambda p: p[0]):
                ids.append(block_id)
                documents.append(doc_id)
                types.append(kind)
                vectors.append(embedding)
    static_vectors.save(target_path, ids, documents, types, np.asarray(vectors, dtype=np.float32))
    return len(ids)


def example_answers(session: Session, settings: Settings, doc_ids: dict[str, str]) -> dict[str, list[dict]]:
    """Replay the chosen benchmark questions from the cache through every pipeline."""
    settings = settings.model_copy(update={"answer_models": settings.eval_answer_models, "llm_offline": True})
    llm = LLMClient(settings)
    questions = {q["id"]: q for q in load_jsonl(BENCHMARK)}
    rows = json.loads((RESULTS_DIR / "results.json").read_text(encoding="utf-8"))["rows"]
    graded = {(r["id"], r["pipeline"]): r for r in rows}
    out: dict[str, list[dict]] = {}
    for name, question_ids in json.loads(EXAMPLES.read_text(encoding="utf-8")).items():
        doc_id = doc_ids[name]
        for qid in question_ids:
            question = questions[qid]["question"]
            replies = {
                p: run_single_shot(session, settings, llm, doc_id, question, p, log=False) for p in ("A", "B")
            }
            replies["agent"] = run_agent(session, settings, llm, doc_id, question, log=False)
            for pipeline, reply in replies.items():
                row = graded[(qid, pipeline)]
                if reply.answer != row["answer"] or (pipeline == "agent" and row["grade"] != "correct"):
                    raise SystemExit(f"{qid} {pipeline}: not the graded benchmark answer, or graded wrong")
            answers = {p: r.model_dump(mode="json") for p, r in replies.items()}
            out.setdefault(doc_id, []).append(
                {"question": question, "kind": questions[qid]["type"], "answers": answers}
            )
    assert llm.api_calls == 0
    return out


def main() -> None:
    settings = get_settings()
    DEMO_DIR.mkdir(exist_ok=True)
    PDF_DIR.mkdir(parents=True, exist_ok=True)
    info = json.loads(DOCUMENTS.read_text(encoding="utf-8"))
    with Session(get_engine()) as session:
        doc_ids = resolve_documents(session)
        if missing := set(info) - set(doc_ids):
            raise SystemExit(f"Not ingested yet: {', '.join(sorted(missing))}")
        titles = {doc_ids[name]: info[name]["title"] for name in info}
        copy_rows(session, DEMO_DIR / "doclens.db", titles)
        count = copy_vectors(DEMO_DIR / static_vectors.VECTORS_FILE, list(titles))
        answers = example_answers(session, settings, doc_ids)
    (DEMO_DIR / ANSWERS_FILE).write_text(json.dumps(answers, ensure_ascii=False, indent=1), encoding="utf-8")
    for doc_id in titles:
        shutil.copyfile(settings.pdf_dir / f"{doc_id}.pdf", PDF_DIR / f"{doc_id}.pdf")
    print(f"{len(titles)} reports, {count} vectors, {sum(map(len, answers.values()))} examples -> {DEMO_DIR}")


if __name__ == "__main__":
    main()
