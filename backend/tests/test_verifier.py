"""The verifier flags seeded wrong numbers and passes right ones (Phase 4 acceptance)."""

import pytest

from app.verify.verifier import verify_answer

EVIDENCE = {
    1: "Total capital expenditure - ₹2,931 crore in fiscal 2026 and ₹1,843 crore in fiscal 2025",
    2: "| Basic EPS | 71.58 | 63.39 |",
}

SEEDED_WRONG = [
    ("Capex was ₹2,391 crore [1].", [1], [], "2,391"),  # digits swapped
    ("Capex was ₹2,931 crore, up 59.0% [1].", [1], [], "59.0"),  # own arithmetic, not computed
    ("Capex rose by ₹1,088 crore [1].", [1], [1080.0], "1,088"),  # differs from the computed result
    ("EPS was 71.58 [1].", [1], [], "71.58"),  # right number, wrong source cited
    ("EPS was 71.6 [2].", [2], [], "71.6"),  # evidence figures may not be rounded
    ("Capex rose 59.1% [1].", [1], [59.0342], "59.1"),  # wrongly rounded result
]


@pytest.mark.parametrize(("answer", "cited", "computed", "bad"), SEEDED_WRONG)
def test_seeded_wrong_numbers_are_flagged(answer, cited, computed, bad) -> None:
    problems = verify_answer(answer, False, cited, EVIDENCE, computed)
    assert len(problems) == 1 and bad in problems[0]


@pytest.mark.parametrize(
    ("answer", "cited", "computed"),
    [
        ("Capex was ₹2,931 crore in fiscal 2026 [1].", [1], []),
        ("Capex rose by ₹1,088 crore, or 59%, from FY 2024-25 to 2025‑26 [1].", [1], [1088.0, 59.0342]),
        ("Capex rose 59.03% [1] and EPS was 71.58 [2].", [1, 2], [59.0342]),
        ("The company is headquartered in Bengaluru [1].", [1], []),
    ],
)
def test_supported_numbers_pass(answer, cited, computed) -> None:
    assert verify_answer(answer, False, cited, EVIDENCE, computed) == []


def test_not_found_and_citation_rules() -> None:
    assert verify_answer("Not found in this document.", True, [], EVIDENCE) == []
    assert "42" in verify_answer("Not found, but probably 42%.", True, [], EVIDENCE)[0]
    assert "[9]" in verify_answer("Capex rose [9].", False, [9, 1], EVIDENCE)[0]
    assert verify_answer("Capex rose.", False, [], EVIDENCE) == ["The answer has no valid citations."]
