"""Run the benchmark: pipelines A, B and the agent, plus the ablations; write results.json and RESULTS.md.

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
from pathlib import Path

from sqlmodel import Session, select

from app.agent.graph import run_agent
from app.answer.numbers import unsupported_numbers
from app.answer.pipelines import PIPELINE_TYPES, run_single_shot
from app.answer.schema import QueryResponse
from app.config import get_settings
from app.db import Document, EvidenceBlock, get_engine
from app.llm.client import LLMClient, LLMError
from app.retrieval.hybrid import retrieve
from eval.ablations import multi_hop_comparison, verifier_ablation
from eval.metrics import recall_at_k
from eval.report import grades_index, write_outputs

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


def row_from(session: Session, q: dict, pipeline: str, resp: QueryResponse) -> dict:
    """What the benchmark keeps of one response. Must not depend on when it was run."""
    cited_ids = [c.evidence_id for c in resp.citations]
    found = session.exec(select(EvidenceBlock).where(EvidenceBlock.id.in_(cited_ids))).all()  # type: ignore[attr-defined]
    texts = {b.id: b.text for b in found}
    llm_steps = [t for t in resp.trace if t.step in {"answer", "agent"}]
    row = {
        "id": q["id"], "pipeline": pipeline, "type": q["type"], "error": None,
        "answer": resp.answer,
        "not_found": resp.not_found,
        "cited_ids": cited_ids,
        "cited_pages": [c.page for c in resp.citations],
        "cited_types": [c.type for c in resp.citations],
        "retrieved_ids": resp.retrieved_ids,
        "retrieved_pages": [page_of(i) for i in resp.retrieved_ids],
        "unsupported": unsupported_numbers(
            resp.answer, [texts[i] for i in cited_ids if i in texts], [c.result for c in resp.computations]
        ),
        "warnings": resp.warnings,
        "model": resp.usage.model,
        # The calls' latency as measured when they were made (kept in the cache).
        "llm_latency_ms": sum(t.ms for t in llm_steps),
        "llm_calls": len(llm_steps),
        "input_tokens": resp.usage.input_tokens,
        "output_tokens": resp.usage.output_tokens,
        "cost_usd": resp.usage.cost_usd,
    }  # fmt: skip
    if pipeline == "agent":
        row |= {
            "route": resp.trace[0].detail["to"],
            "computations": [c.model_dump() for c in resp.computations],
            "verifier_retry": any(t.step == "verify" and t.detail["problems"] for t in resp.trace),
        }
    return row


def run_pipeline(
    session: Session, llm: LLMClient, questions: list[dict], doc_ids: dict[str, str], pipeline: str,
    offline: bool, max_live: int,
) -> list[dict]:  # fmt: skip
    settings = get_settings()
    rows = []
    if pipeline == "agent":  # multi-hop first: they decide the acceptance check if quota runs out
        questions = sorted(questions, key=lambda q: q["type"] != "multi_hop")
    for q in questions:
        row: dict = {"id": q["id"], "pipeline": pipeline, "type": q["type"], "error": None}
        doc_id = doc_ids.get(q["document"])
        if doc_id is None:
            rows.append(row | {"error": f"document {q['document']} is not ingested"})
            continue
        cache_only = offline or llm.api_calls >= max_live
        try:
            if pipeline == "agent":
                resp = run_agent(session, settings, llm, doc_id, q["question"], offline=cache_only, log=False)
            else:  # the first answer as given; the verifier's retry is measured in its own ablation
                resp = run_single_shot(
                    session, settings, llm, doc_id, q["question"], pipeline,
                    offline=cache_only, log=False, retry=False,
                )  # fmt: skip
        except LLMError as exc:
            rows.append(row | {"error": f"{type(exc).__name__}: {exc}"[:200]})
            continue
        rows.append(row_from(session, q, pipeline, resp))
        print(f"  {pipeline} {q['id']:<8} {'cached' if resp.usage.cached else 'LIVE  '} {resp.answer[:70]!r}")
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
    parser.add_argument("--all", action="store_true", help="every pipeline plus the ablations")
    parser.add_argument("--pipelines", default="A,B,agent")
    parser.add_argument("--offline", action="store_true", help="cache only; fails rows not in the cache")
    parser.add_argument("--max-live", type=int, default=200, help="live API calls allowed in this run")
    parser.add_argument("--questions", type=Path, default=BENCHMARK)
    args = parser.parse_args()

    base = get_settings()
    llm = LLMClient(
        base.model_copy(update={"answer_models": base.eval_answer_models}),
        min_interval_s=base.eval_call_interval_s,  # stay under the per-minute token limit
    )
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
    index = grades_index(grades)
    extra = {
        "multi_hop": multi_hop_comparison(questions, rows, index),
        "verifier_ablation": verifier_ablation(
            session, llm, questions, rows, doc_ids, row_from, index, offline, max_live
        ),
    }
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
    return rows, write_outputs(results_dir, md_path, questions, rows, grades, ablation, config, extra)


if __name__ == "__main__":
    main()
