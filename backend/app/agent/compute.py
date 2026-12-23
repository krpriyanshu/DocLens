"""The `compute` tool: arithmetic on numbers that carry their evidence.

Expressions are parsed with `ast` and walked by hand (numbers, names, + - * /, unary minus,
parentheses, percent). Nothing is ever executed. Every input must really appear in the
evidence it cites; a bare number in the expression must be a plain constant such as 100.
"""

from __future__ import annotations

import ast
import math
import operator
import re

from pydantic import BaseModel, ConfigDict, Field

from app.answer.numbers import extract_numbers, same_value

MAX_EXPR_CHARS = 200
# Percent, averages, months, and unit conversions (thousand, lakh, million, crore, billion).
CONSTANTS = {0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 10.0, 12.0, 100.0, 1e3, 1e5, 1e6, 1e7, 1e9}
_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}
_ASCII = str.maketrans({"×": "*", "÷": "/", "−": "-", "–": "-"})
_PERCENT = re.compile(r"(\d+(?:\.\d+)?)\s*%(?!\s*[\w(.])")


class ComputeError(ValueError):
    """The message is shown to the model so it can correct its call."""


class ComputeInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: str = Field(max_length=40)  # as printed in the evidence, e.g. "1,78,650"
    evidence: int  # evidence number that contains it


class ComputeResult(BaseModel):
    id: str  # "c1", usable as an input of later calls
    expr: str  # with the values filled in
    result: float
    evidence: list[int]


def _walk(node: ast.AST, names: dict[str, float]) -> float:
    if isinstance(node, ast.Expression):
        return _walk(node.body, names)
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return float(node.value)
    if isinstance(node, ast.Name):
        if node.id not in names:
            raise ComputeError(f"unknown name '{node.id}'")
        return names[node.id]
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        value = _walk(node.operand, names)
        return -value if isinstance(node.op, ast.USub) else value
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        left, right = _walk(node.left, names), _walk(node.right, names)
        if isinstance(node.op, ast.Div) and right == 0:
            raise ComputeError("division by zero")
        return _OPS[type(node.op)](left, right)
    raise ComputeError("only numbers, input names, + - * /, percent and parentheses are allowed")


def _parse(expr: str) -> ast.Expression:
    if len(expr) > MAX_EXPR_CHARS:
        raise ComputeError("the expression is too long")
    try:
        return ast.parse(_PERCENT.sub(r"(\1/100)", expr.translate(_ASCII)).strip(), mode="eval")
    except (SyntaxError, ValueError, RecursionError, MemoryError) as exc:
        raise ComputeError("the expression is not valid arithmetic") from exc


def evaluate(expr: str, names: dict[str, float] | None = None) -> float:
    value = _walk(_parse(expr), names or {})
    if not math.isfinite(value):
        raise ComputeError("the result is not a finite number")
    return value


def _input_value(name: str, item: ComputeInput, evidence: dict[int, str]) -> float:
    if item.evidence not in evidence:
        raise ComputeError(f"input {name}: evidence [{item.evidence}] does not exist")
    numbers = extract_numbers(item.value, keep_years=True)
    if len(numbers) != 1:
        raise ComputeError(f"input {name}: '{item.value}' is not a single number")
    value = numbers[0].value
    if not any(same_value(value, n.value) for n in extract_numbers(evidence[item.evidence], keep_years=True)):
        raise ComputeError(f"input {name}: {item.value} does not appear in evidence [{item.evidence}]")
    return value


def run_compute(
    expr: str, inputs: dict[str, ComputeInput], evidence: dict[int, str], earlier: list[ComputeResult]
) -> ComputeResult:
    """Check the inputs against their evidence, then calculate."""
    tree = _parse(expr)
    names = {c.id: c.result for c in earlier}
    clash = names.keys() & inputs.keys()
    if clash:
        raise ComputeError(f"input name {sorted(clash)[0]} is already an earlier result")
    names |= {name: _input_value(name, item, evidence) for name, item in inputs.items()}
    used = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    if not used:
        raise ComputeError("pass the document's numbers as named inputs with their evidence number")
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            if float(node.value) not in CONSTANTS:
                raise ComputeError(f"{node.value} must be a named input with its evidence number")
    result = _walk(tree, names)
    if not math.isfinite(result):
        raise ComputeError("the result is not a finite number")
    sources = {inputs[n].evidence for n in used & inputs.keys()}
    sources |= {n for c in earlier if c.id in used for n in c.evidence}
    filled = re.sub(r"[A-Za-z_]\w*", lambda m: f"{names[m.group()]:.12g}", expr.translate(_ASCII))
    return ComputeResult(
        id=f"c{len(earlier) + 1}", expr=filled, result=round(result, 6), evidence=sorted(sources)
    )
