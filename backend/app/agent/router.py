"""Decide between a single-shot answer and the agent, by rule (no LLM call, so no quota)."""

from __future__ import annotations

import re
from typing import Literal

Route = Literal["single", "agent"]

_CHANGE = r"(?:chang\w*|grow\w*|grew|increas\w*|decreas\w*|ris(?:e|en|ing)|rose|fall\w*|fell|declin\w*|drop\w*|differ\w*|higher|lower|more|less)"
_RULES = [
    # an amount of change: "how much did X grow", "by what percentage did Y fall"
    rf"\b(?:how much|how many|what percent\w*|what amount|what)\b.*\b{_CHANGE}\b",
    # derived measures that usually have to be calculated
    r"\b(?:growth rate|percentage change|difference|ratio|margin|combined|average|cagr|times as|proportion|net of|minus|per employee|per share as)\b",
    # one figure as a share of another: "what share of its X did Y ..."
    r"\bwhat (?:share|percent\w*|fraction|part) of (?:its|the|their)\b.*\b(?:did|does|do|was|were|is|are)\b",
    # comparing two things or periods
    r"\b(?:compare[ds]?|versus|vs\.?|year[- ]on[- ]year|year[- ]over[- ]year)\b",
    r"\b(?:from|between)\b.*\b(?:19|20)\d{2}\b.*\b(?:to|and)\b.*\b(?:19|20)\d{2}\b",
    # two questions in one
    r",? and (?:what|why|how|which|who|when|where)\b",
]
_MULTI_STEP = re.compile("|".join(f"(?:{r})" for r in _RULES), re.IGNORECASE)


def route(question: str) -> Route:
    return "agent" if _MULTI_STEP.search(question) else "single"
