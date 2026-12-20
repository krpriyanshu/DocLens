"""Run the benchmark: pipelines A and B plus the retrieval ablation; write results.json and RESULTS.md.

    python -m eval.run --all                 # live calls allowed (within --max-live), cache first
    python -m eval.run --all --offline       # cache only: must make zero API calls
    python -m eval.run --pipelines B --max-live 40

Every answer comes from EVAL_ANSWER_MODELS (one pinned model) so A and B differ only in
their evidence. Questions the model could not answer today (quota) are "not run" and are
filled in by a later run; cached answers replay for free.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from sqlmodel import Session, select

from app.answer.numbers import unsupported_numbers
from app.answer.pipelines import PIPELINE_TYPES, run_single_shot
from app.config import get_settings
from app.db import Document, EvidenceBlock, get_engine
from app.llm.client import LLMClient, LLMError
from app.retrieval.hybrid import retrieve
from eval.metrics import recall_at_k
from eval.report import write_outputs

HERE = Path(__file__).parent
BENCHMARK = HERE / "benchmark.jsonl"
DOCUMENTS = HERE / "documents.json"
GRADES = HERE / "grades.jsonl"
RESULTS_DIR = HERE / "results"
RESULTS_MD = HERE.parent.parent / "RESULTS.md"  # repo root


def load_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def page_of(block_id: str) -> int:
    return int(block_id.split("-p")[1].split("-")[0])


def resolve_documents(session: Session) -> dict[str, str]:
    """Benchmark document names -> DocLens ids, matched by the PDF's SHA-256 (survives re-uploads)."""
    wanted = json.loads(DOCUMENTS.read_text(encoding="utf-8"))
    ids: dict[str, str] = {}
    for name, info in wanted.items():
        doc = session.exec(select(Document).where(Document.sha256 == info["sha256"])).first()
        if doc is not None and doc.status == "ready":
            ids[name] = doc.id
    return ids


def run_pipeline(
    session: Session, llm: LLMClient, questions: list[dict], doc_ids: dict[str, str], pipeline: str,
    offline: bool, max_live: int,
) -> list[dict]:  # fmt: skip
    settings = get_settings()
    rows = []
    for q in questions:
        row: dict = {"id": q["id"], "pipeline": pipeline, "type": q["type"], "error": None}
        doc_id = doc_ids.get(q["document"])
        if doc_id is None:
            rows.append(row | {"error": f"document {q['document']} is not ingested"})
            continue
        cache_only = offline or llm.api_calls >= max_live
        try:
            resp = run_single_shot(
                session, settings, llm, doc_id, q["question"], pipeline, offline=cache_only, log=False
            )
        except LLMError as exc:
            rows.append(row | {"error": f"{type(exc).__name__}: {exc}"[:200]})
            continue
        cited_ids = [c.evidence_id for c in resp.citations]
        texts = {
            b.id: b.text for b in session.exec(select(EvidenceBlock).where(EvidenceBlock.id.in_(cited_ids)))
        }  # type: ignore[attr-defined]
        answer_step = next((t for t in resp.trace if t.step == "answer"), None)
        row |= {
            "answer": resp.answer,
            "not_found": resp.not_found,
            "cited_ids": cited_ids,
            "cited_pages": [c.page for c in resp.citations],
            "cited_types": [c.type for c in resp.citations],
            "retrieved_ids": resp.retrieved_ids,
            "retrieved_pages": [page_of(i) for i in resp.retrieved_ids],
            "unsupported": unsupported_numbers(resp.answer, [texts[i] for i in cited_ids if i in texts]),
            "warnings": resp.warnings,
            "model": resp.usage.model,
            # The answer call's latency as measured when it was made (kept in the cache).
            "llm_latency_ms": answer_step.ms if answer_step else 0,
            "input_tokens": resp.usage.input_tokens,
            "output_tokens": resp.usage.output_tokens,
            "cost_usd": resp.usage.cost_usd,
        }
        rows.append(row)
        print(f"  {pipeline} {q['id']:<8} {'cached' if resp.usage.cached else 'LIVE  '} {resp.answer[:70]!r}")
        if not resp.usage.cached and settings.eval_call_interval_s > 0:
            time.sleep(settings.eval_call_interval_s)  # stay under the per-minute token limit
    return rows


def retrieval_ablation(session: Session, questions: list[dict], doc_ids: dict[str, str]) -> dict:
    """recall@5 for vector-only, BM25-only and hybrid search over all block types (no LLM)."""
    settings = get_settings()
    out = {}
    answerable = [q for q in questions if q["type"] != "unanswerable" and q["document"] in doc_ids]
    for mode in ("vector", "bm25", "hybrid"):
        hits = 0
        for q in answerable:
            result = retrieve(
                session, settings, doc_ids[q["document"]], q["question"], PIPELINE_TYPES["B"], mode=mode
            )
            hits += recall_at_k({"retrieved_pages": [page_of(i) for i in result.ids]}, q["gold_pages"])
        out[mode] = {"k": hits, "n": len(answerable)}
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--all", action="store_true", help="pipelines A and B plus the retrieval ablation")
    parser.add_argument("--pipelines", default="A,B")
    parser.add_argument("--offline", action="store_true", help="cache only; fails rows not in the cache")
    parser.add_argument("--max-live", type=int, default=200, help="live API calls allowed in this run")
    parser.add_argument("--questions", type=Path, default=BENCHMARK)
    args = parser.parse_args()

    base = get_settings()
    llm = LLMClient(base.model_copy(update={"answer_models": base.eval_answer_models}))
    with Session(get_engine()) as session:
        doc_ids = resolve_documents(session)
        rows, paths = run_benchmark(
            session, llm, load_jsonl(args.questions), doc_ids, args.pipelines.split(","),
            args.offline, args.max_live, load_jsonl(GRADES), RESULTS_DIR, RESULTS_MD,
        )  # fmt: skip
    not_run = sum(1 for r in rows if r.get("error"))
    print(f"\nLive API calls this run: {llm.api_calls}. Rows not run: {not_run}.")
    for p in paths:
        print(f"Wrote {p}")


def run_benchmark(
    session: Session, llm: LLMClient, questions: list[dict], doc_ids: dict[str, str], pipelines: list[str],
    offline: bool, max_live: int, grades: list[dict], results_dir: Path, md_path: Path,
) -> tuple[list[dict], list[Path]]:  # fmt: skip
    settings = get_settings()
    rows: list[dict] = []
    for pipeline in pipelines:
        print(f"Pipeline {pipeline}: {len(questions)} questions")
        rows += run_pipeline(session, llm, questions, doc_ids, pipeline, offline, max_live)
    ablation = retrieval_ablation(session, questions, doc_ids)
    config = {
        "answer_model": settings.eval_answer_models,
        "embed_model": settings.embed_model,
        "retrieval": {
            "retrieve_k": settings.retrieve_k,
            "final_k": settings.final_k,
            "rrf_k": settings.rrf_k,
        },
        "documents": dict(sorted(doc_ids.items())),
        "questions": len(questions),
    }
    return rows, write_outputs(results_dir, md_path, questions, rows, grades, ablation, config)


if __name__ == "__main__":
    main()
