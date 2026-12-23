"""compute: right results, and nothing but arithmetic on cited numbers. Expected values worked by hand."""

import pytest

from app.agent.compute import ComputeError, ComputeInput, evaluate, run_compute

EVIDENCE = {
    1: "Revenue ₹1,320 crore in FY26 against ₹1,200 crore in FY25; other income fell by (45).",
    2: "Net profit was ₹330 crore.",
}


def inp(value: str, evidence: int) -> ComputeInput:
    return ComputeInput(value=value, evidence=evidence)


@pytest.mark.parametrize(
    ("expr", "expected"),
    [("2 + 3 * 4", 14), ("(2 + 3) × 4", 20), ("10 ÷ 4", 2.5), ("-(3 − 5)", 2), ("200 * 15%", 30)],
)
def test_arithmetic(expr: str, expected: float) -> None:
    assert evaluate(expr) == pytest.approx(expected)


@pytest.mark.parametrize(
    "expr",
    [
        "__import__('os').system('dir')", "abs(-1)", "a.b", "[1][0]", "2 ** 9", "1 if 1 else 2", "'a' * 3",
        "True + 1", "x := 5", "1; 2", "", "7 // 2", "5 % 3", "(" * 150, "1/0", "9" * 201,
    ],
)  # fmt: skip
def test_rejects_anything_else(expr: str) -> None:
    with pytest.raises(ComputeError):
        evaluate(expr)


def test_growth_carries_its_sources() -> None:
    # (1320 - 1200) / 1200 * 100 = 10
    c = run_compute("(a - b) / b * 100", {"a": inp("1,320", 1), "b": inp("₹1,200", 1)}, EVIDENCE, [])
    assert (c.id, c.result, c.evidence) == ("c1", 10.0, [1])
    assert c.expr == "(1320 - 1200) / 1200 * 100"
    # 330 / 1320 * 100 = 25, then half of it through the earlier result
    d = run_compute("p / a * 100", {"p": inp("330", 2), "a": inp("1,320", 1)}, EVIDENCE, [c])
    assert (d.id, d.result, d.evidence) == ("c2", 25.0, [1, 2])
    assert run_compute("c2 / 2", {}, EVIDENCE, [c, d]).result == 12.5


@pytest.mark.parametrize(
    ("expr", "inputs", "message"),
    [
        ("a * 2", {"a": inp("1,999", 1)}, "does not appear"),  # invented number
        ("a * 2", {"a": inp("330", 1)}, "does not appear"),  # real number, wrong evidence
        ("a * 2", {"a": inp("330", 7)}, "does not exist"),
        ("a - 1200", {"a": inp("1,320", 1)}, "named input"),  # smuggled document number
        ("a * 15%", {"a": inp("1,320", 1)}, "named input"),
        ("1 + 1", {}, "named inputs"),
        ("a / (a - a)", {"a": inp("330", 2)}, "division by zero"),
        ("a + b", {"a": inp("330", 2)}, "unknown name"),
        ("a + 1", {"a": inp("330 and 340", 2)}, "single number"),
    ],
)
def test_inputs_must_come_from_their_evidence(expr, inputs, message) -> None:
    with pytest.raises(ComputeError, match=message):
        run_compute(expr, inputs, EVIDENCE, [])
