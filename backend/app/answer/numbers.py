"""Find numbers in answers and evidence, for the faithfulness metric and the verifier.

Handles Indian digit grouping (3,52,095), decimals, percentages, currency signs, and
accounting negatives "(546)". Skips citation markers like [2], years such as 2026 or 2025-26, and
digits glued to letters (FY26, Q4, ISO 14001 stays, but "Scope3" does not count).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# A number not glued to a letter, digit or decimal point on the left.
_NUMBER = re.compile(
    r"(?<![\w.])(?P<neg>[(\-−–]\s?)?(?:₹|Rs\.?\s?|\$|`)?\s?"
    r"(?P<num>\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"(?P<close>\))?(?P<pct>\s?%)?(?![\w])"
)
_CITATION = re.compile(r"\[\d+(?:\s*,\s*\d+)*\]")
# "2025-26" / "2025‑26" is one label for a financial year, not the number 26.
_YEAR_SPAN = re.compile(r"(?<!\d)(?:19|20)\d{2}\s?[-–‑/]\s?\d{2}(?!\d)")
YEAR_RANGE = (1900, 2100)


@dataclass(frozen=True)
class Number:
    raw: str
    value: float
    percent: bool


def _is_year(raw: str, value: float, percent: bool) -> bool:
    return not percent and raw.isdigit() and len(raw) == 4 and YEAR_RANGE[0] <= value <= YEAR_RANGE[1]


def extract_numbers(text: str, keep_years: bool = False) -> list[Number]:
    text = _CITATION.sub(" ", text)
    if not keep_years:
        text = _YEAR_SPAN.sub(" ", text)
    found: list[Number] = []
    for m in _NUMBER.finditer(text):
        raw = m.group("num")
        value = float(raw.replace(",", ""))
        percent = bool(m.group("pct"))
        if not keep_years and _is_year(raw, value, percent):
            continue
        neg = m.group("neg") or ""
        # "(546)" is negative; a lone "(" before a number is just a bracket, e.g. "(546 crore)".
        if neg.strip() == "(" and not m.group("close"):
            neg = ""
        if neg.strip() in {"-", "−", "–", "("}:
            value = -value
        found.append(Number(raw=raw, value=value, percent=percent))
    return found


def same_value(a: float, b: float) -> bool:
    """Equal after normalising formatting (27.9 == 27.90); signs are ignored because
    reports print decreases both as "(546)" and as "546" in prose."""
    return abs(abs(a) - abs(b)) <= 1e-9 * max(1.0, abs(a), abs(b))


def rounds_to(raw: str, value: float) -> bool:
    """`raw` is `value` rounded to the decimals `raw` shows ("16.5" for 16.479); signs are ignored."""
    decimals = len(raw.partition(".")[2])
    return abs(abs(float(raw.replace(",", ""))) - abs(value)) <= 0.5 * 10**-decimals + 1e-9


def unsupported_numbers(answer: str, evidence: list[str], computed: list[float] | None = None) -> list[str]:
    """Numbers in the answer found neither in any evidence text nor among computed results.

    Evidence numbers must match exactly; computed results may be shown rounded.
    """
    pool = [n.value for text in evidence for n in extract_numbers(text, keep_years=True)]
    return [
        n.raw
        for n in extract_numbers(answer)
        if not any(same_value(n.value, p) for p in pool)
        and not any(rounds_to(n.raw, c) for c in computed or [])
    ]
