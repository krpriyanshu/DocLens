"""Extra comparisons for RESULTS.md: verifier on vs off, and single-shot vs agent on multi-hop questions."""

from __future__ import annotations

from typing import Any

from sqlmodel import Session

from app.answer.pipelines import run_single_shot
from app.config import get_settings
from app.llm.client import LLMClient, LLMError
from eval.metrics import grade, percentile

Row = dict[str, Any]


def verifier_ablation(
    session: Session, llm: LLMClient, questions: list[dict], rows: list[Row], doc_ids: dict[str, str],
    row_from: Any, grades: dict, offline: bool, max_live: int,
) -> dict[str, dict[str, int]]:  # fmt: skip
    """Off: the answer as first given. On: flagged answers get the one retry the app gives them."""
    by_id = {q["id"]: q for q in questions}
    out: dict[str, dict[str, int]] = {}
    for pipeline in ("A", "B"):
        run = [r for r in rows if r["pipeline"] == pipeline and not r.get("error")]
        if not run:
            continue
        s = {"n": len(run), "flagged": 0, "fixed": 0, "still_flagged": 0, "not_run": 0}
        s |= {"correct_off": 0, "correct_on": 0, "faithful_off": 0, "faithful_on": 0}
        for row in run:
            q, after = by_id[row["id"]], row
            if row["warnings"]:
                s["flagged"] += 1
                try:
                    resp = run_single_shot(
                        session, get_settings(), llm, doc_ids[q["document"]], q["question"], pipeline,
                        offline=offline or llm.api_calls >= max_live, log=False, strict_retry=True,
                    )  # fmt: skip
                    after = row_from(session, q, pipeline, resp)
                    s["still_flagged" if after["warnings"] else "fixed"] += 1
                except LLMError:
                    s["not_run"] += 1
            for name, r in (("off", row), ("on", after)):
                s[f"correct_{name}"] += grade(q, r, grades) == "correct"
                s[f"faithful_{name}"] += not r["unsupported"]
        out[pipeline] = s
    return out


def multi_hop_comparison(questions: list[dict], rows: list[Row], grades: dict) -> dict[str, dict[str, Any]]:
    """Accuracy, LLM calls, latency, tokens and cost on the multi-hop questions, per pipeline."""
    by_id = {q["id"]: q for q in questions}
    out: dict[str, dict[str, Any]] = {}
    for pipeline in sorted({r["pipeline"] for r in rows}):
        run = [
            r
            for r in rows
            if r["pipeline"] == pipeline and by_id[r["id"]]["type"] == "multi_hop" and not r.get("error")
        ]
        if not run:
            continue
        n = len(run)
        out[pipeline] = {
            "n": n,
            "correct": sum(grade(by_id[r["id"]], r, grades) == "correct" for r in run),
            "llm_calls_mean": round(sum(r["llm_calls"] for r in run) / n, 1),
            "latency_p50_ms": percentile([float(r["llm_latency_ms"]) for r in run], 50),
            "tokens_mean": round(sum(r["input_tokens"] + r["output_tokens"] for r in run) / n),
            "cost_usd": round(sum(r["cost_usd"] for r in run), 6),
        }
    return out
