"""Hand-grade benchmark answers the rules cannot grade, and tag causes of wrong answers.

    python -m eval.grade            # asks only about answers still needing a human
    python -m eval.run --all --offline   # then recompute results (free)

Grades go to eval/grades.jsonl, keyed by question, pipeline and a hash of the answer text,
so a changed answer is asked about again. No LLM is involved (spec: no LLM judge).
"""

from __future__ import annotations

import json

from eval.metrics import answer_sha, auto_cause, grade
from eval.report import CAUSES, grades_index
from eval.run import BENCHMARK, GRADES, RESULTS_DIR, load_jsonl

GRADE_KEYS = {"c": "correct", "p": "partly", "w": "wrong"}
TAGGABLE = [c for c in CAUSES if c != "untagged"]


def _ask(prompt: str, allowed: set[str]) -> str:
    while True:
        answer = input(prompt).strip().lower()
        if answer in allowed:
            return answer


def main() -> None:
    questions = {q["id"]: q for q in load_jsonl(BENCHMARK)}
    rows = json.loads((RESULTS_DIR / "results.json").read_text(encoding="utf-8"))["rows"]
    grades = grades_index(load_jsonl(GRADES))
    todo = []
    from_b = {(r["id"], r["answer"]) for r in rows if r["pipeline"] == "B" and not r.get("error")}
    for r in rows:
        if r["pipeline"] == "agent" and (r["id"], r.get("answer")) in from_b:
            continue  # the same answer is asked about once, as pipeline B
        q = questions.get(r["id"])
        if q is None or r.get("error"):
            continue
        g = grade(q, r, grades)
        hand = grades.get((r["id"], r["pipeline"], answer_sha(r["answer"])), {})
        needs_cause = g in {"wrong", "partly"} and not hand.get("cause") and auto_cause(q, r) is None
        if g == "ungraded" or needs_cause:
            todo.append((q, r, g))
    print(f"{len(todo)} answers need you. Keys: c = correct, p = partly, w = wrong, s = skip, q = quit.\n")
    with GRADES.open("a", encoding="utf-8") as out:
        for i, (q, r, g) in enumerate(todo, 1):
            print(f"[{i}/{len(todo)}] {q['id']} pipeline {r['pipeline']} ({q['type']})")
            print(f"  Q:    {q['question']}")
            print(f"  GOLD: {q['gold_answer']}  (pages {q['gold_pages']})")
            print(f"  ANS:  {r['answer']}")
            print(f"  cited pages {r['cited_pages']}; numbers not in evidence: {r['unsupported'] or 'none'}")
            if g == "ungraded":
                key = _ask("  grade [c/p/w/s/q]: ", {"c", "p", "w", "s", "q"})
                if key == "q":
                    break
                if key == "s":
                    continue
                g = GRADE_KEYS[key]
            cause = None
            if g in {"wrong", "partly"}:
                cause = auto_cause(q, r)
                if cause is None:
                    for n, c in enumerate(TAGGABLE, 1):
                        print(f"    {n}. {c}")
                    cause = TAGGABLE[
                        int(_ask("  cause number: ", {str(n) for n in range(1, len(TAGGABLE) + 1)})) - 1
                    ]
            entry = {
                "id": q["id"],
                "pipeline": r["pipeline"],
                "answer_sha": answer_sha(r["answer"]),
                "grade": g,
                "cause": cause,
            }
            out.write(json.dumps(entry, ensure_ascii=False) + "\n")
            out.flush()
            print()
    print("Saved to eval/grades.jsonl. Now run: python -m eval.run --all --offline")


if __name__ == "__main__":
    main()
