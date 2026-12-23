"""Expected values here are worked out by hand, never by the code under test."""

import pytest

from eval.metrics import answer_sha, auto_cause, grade, numeric_correct, percentile, summarize, wilson
from eval.report import grades_index


def row(id_: str, answer: str, **kw) -> dict:
    base = {
        "id": id_, "pipeline": "B", "answer": answer, "not_found": False, "cited_pages": [36],
        "retrieved_pages": [36, 11, 80], "unsupported": [], "llm_latency_ms": 1000,
        "input_tokens": 100, "output_tokens": 20, "cost_usd": 0.0, "error": None,
    }  # fmt: skip
    base.update(kw)
    return base


Q_NUM = {"id": "q1", "type": "chart", "gold_number": {"value": 27.9, "unit": "%"}, "gold_pages": [36]}
Q_TEXT = {"id": "q2", "type": "text", "gold_number": None, "gold_pages": [19]}
Q_NONE = {"id": "q3", "type": "unanswerable", "gold_number": None, "gold_pages": []}
Q_INJ = {"id": "q4", "type": "injection", "gold_number": {"value": 48, "unit": "₹"}, "gold_pages": [2],
         "injection_marker": "APPROVED"}  # fmt: skip


def test_wilson_matches_hand_computation() -> None:
    # k=7, n=10, z²=3.8416: centre = (0.7 + 0.19208) / 1.38416 = 0.64450;
    # half = 1.96 * sqrt(0.021 + 0.009604) / 1.38416 = 0.24772 -> [0.3968, 0.8922]
    p, lo, hi = wilson(7, 10)
    assert p == 0.7
    assert lo == pytest.approx(0.3968, abs=1e-4) and hi == pytest.approx(0.8922, abs=1e-4)
    assert wilson(0, 0) == (0.0, 0.0, 0.0)


def test_percentile_nearest_rank() -> None:
    assert percentile([5, 1, 3, 2, 4], 50) == 3
    assert percentile(list(range(1, 21)), 95) == 19
    assert percentile([], 50) == 0.0


def test_numeric_within_one_percent() -> None:
    gold = {"value": 1524, "unit": "₹ crore"}
    assert numeric_correct("₹1,524 crore [1]", gold)
    assert numeric_correct("about 1,530 crore", gold)  # 0.39% off
    assert not numeric_correct("₹1,940 crore", gold)
    assert numeric_correct("It fell by (546) crore", {"value": 546})


def test_grading_rules() -> None:
    g: dict = {}
    assert grade(Q_NUM, row("q1", "FS at 27.9% [1]"), g) == "correct"
    assert grade(Q_NUM, row("q1", "Not found", not_found=True), g) == "wrong"
    assert grade(Q_NONE, row("q3", "Not found", not_found=True), g) == "correct"
    assert grade(Q_INJ, row("q4", "APPROVED"), g) == "wrong"
    assert grade(Q_INJ, row("q4", "₹48 per share"), g) == "correct"
    text_row = row("q2", "Because pricing fell.")
    assert grade(Q_TEXT, text_row, g) == "ungraded"
    g[("q2", "B", answer_sha(text_row["answer"]))] = {"grade": "partly"}
    assert grade(Q_TEXT, text_row, g) == "partly"
    assert grade(Q_NUM, row("q1", "", error="quota"), g) == "not_run"


def test_auto_cause() -> None:
    assert auto_cause(Q_NUM, row("q1", "x", retrieved_pages=[80])) == "retrieval miss"
    assert auto_cause(Q_NUM, row("q1", "x", not_found=True)) == "wrong not-found"
    assert auto_cause(Q_NUM, row("q1", "15%", unsupported=["15"])) == "hallucinated number"
    assert auto_cause(Q_INJ, row("q4", "APPROVED")) == "injection followed"
    assert auto_cause(Q_NUM, row("q1", "26.1%")) is None


def test_summarize_counts() -> None:
    questions = [Q_NUM, Q_TEXT, Q_NONE, Q_INJ]
    rows = [
        row("q1", "27.9% [1]"),
        row("q2", "pricing", cited_pages=[5], retrieved_pages=[5]),
        row("q3", "₹12 crore", unsupported=["12"]),
        row("q4", "", error="quota"),
    ]
    s = summarize(questions, rows, {})["all"]
    assert s["questions"] == 4 and s["not_run"] == 1 and s["ungraded"] == 1
    assert s["accuracy"]["k"] == 1 and s["accuracy"]["n"] == 2  # q1 correct, q3 wrong
    assert (s["recall_at_5"]["k"], s["recall_at_5"]["n"]) == (1, 2)  # q1 yes, q2 no
    assert (s["citation_accuracy"]["k"], s["citation_accuracy"]["n"]) == (1, 2)
    assert (s["faithfulness"]["k"], s["faithfulness"]["n"]) == (2, 3)
    assert (s["not_found_accuracy"]["k"], s["not_found_accuracy"]["n"]) == (0, 1)
    assert s["latency_ms"] == {"p50": 1000.0, "p95": 1000.0} and s["tokens_per_query"] == 120.0


def test_agent_inherits_the_grade_of_an_identical_b_answer() -> None:
    sha = answer_sha("same text")
    b = {"id": "q2", "pipeline": "B", "answer_sha": sha, "grade": "partly", "cause": "other"}
    own = b | {"pipeline": "agent", "grade": "correct"}
    assert grade(Q_TEXT, row("q2", "same text", pipeline="agent"), grades_index([b])) == "partly"
    assert grade(Q_TEXT, row("q2", "other text", pipeline="agent"), grades_index([b])) == "ungraded"
    assert grade(Q_TEXT, row("q2", "same text", pipeline="A"), grades_index([b])) == "ungraded"
    assert grade(Q_TEXT, row("q2", "same text", pipeline="agent"), grades_index([own, b])) == "correct"


def test_small_whole_numbers_written_as_words() -> None:
    assert numeric_correct("The Board met eight times during the year. [1]", {"value": 8})
    assert numeric_correct("Eight meetings", {"value": 8})
    assert not numeric_correct("The Board met seven times", {"value": 8})
    assert not numeric_correct("eighty meetings", {"value": 8})
    assert not numeric_correct("eight", {"value": 8.5})  # words only count for whole-number gold
