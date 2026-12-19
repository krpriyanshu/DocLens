"""Give each chart region the text a reader needs: its labels and the headings above it.

Drawing clusters often hold only the marks (a donut ring, the bars): data labels, legends and
section headings are separate text, sometimes well outside. Without them the vision model
guesses titles and series names (e.g. calls a lease chart "capital expenditure").
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import pymupdf

_WORD = re.compile(r"[A-Za-z]{3,}")


@dataclass
class ContextSettings:
    label_max_words: int = 8  # data labels and legend entries are short
    label_max_gap: float = 60.0  # points between a label and the marks it belongs to
    label_band_slack: float = 15.0  # a label may sit a little above/below the marks
    heading_max_words: int = 12
    heading_max_distance: float = 150.0
    heading_lines: int = 3


@dataclass
class Line:
    rect: pymupdf.Rect
    text: str


def text_lines(page: pymupdf.Page) -> list[Line]:
    lines: list[Line] = []
    for block in page.get_text("dict").get("blocks", []):
        for line in block.get("lines", []):
            text = " ".join("".join(s["text"] for s in line.get("spans", [])).split())
            if text:
                lines.append(Line(pymupdf.Rect(line["bbox"]), text))
    return lines


def _gap(a: pymupdf.Rect, b: pymupdf.Rect) -> float:
    """Horizontal distance between two rects (0 when they overlap horizontally)."""
    return max(b.x0 - a.x1, a.x0 - b.x1, 0.0)


def attach_labels(rects: list[pymupdf.Rect], lines: list[Line], cfg: ContextSettings) -> list[pymupdf.Rect]:
    """Grow each region to include short text lines level with it; each line joins its nearest region."""
    grown = [pymupdf.Rect(r) for r in rects]
    for line in lines:
        if len(line.text.split()) > cfg.label_max_words:
            continue
        cy = (line.rect.y0 + line.rect.y1) / 2
        best, best_gap = None, cfg.label_max_gap
        for i, rect in enumerate(rects):
            if not rect.y0 - cfg.label_band_slack <= cy <= rect.y1 + cfg.label_band_slack:
                continue
            gap = _gap(rect, line.rect)
            if gap <= best_gap:
                best, best_gap = i, gap
        if best is not None:
            grown[best] |= line.rect
    return grown


def headings_above(rect: pymupdf.Rect, lines: list[Line], cfg: ContextSettings) -> list[str]:
    """The nearest short lines above the region (section titles, 'Standalone' / 'Consolidated')."""
    above = [
        line
        for line in lines
        if line.rect.y1 <= rect.y0 + 2
        and rect.y0 - line.rect.y1 <= cfg.heading_max_distance
        and len(line.text.split()) <= cfg.heading_max_words
        and _WORD.search(line.text)  # a bare number is a data label, not a heading
    ]
    nearest = sorted(above, key=lambda line: rect.y0 - line.rect.y1)[: cfg.heading_lines]
    seen: list[str] = []
    for line in sorted(nearest, key=lambda line: (line.rect.y0, line.rect.x0)):
        if line.text not in seen:
            seen.append(line.text)
    return seen


def describe_context(headings: list[str], inside: str, max_chars: int) -> str:
    parts = []
    if headings:
        parts.append("Headings above: " + " / ".join(headings) + ".")
    parts.append("Text in the region: " + (inside or "(none)"))
    return " ".join(parts)[:max_chars]
