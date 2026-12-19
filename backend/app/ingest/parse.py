"""PDF validation and text-block extraction with PyMuPDF."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf

PDF_SIGNATURE = b"%PDF-"
_WS = re.compile(r"\s+")

BBox = tuple[float, float, float, float]


class PdfValidationError(ValueError):
    """The file cannot be ingested; the message is shown to the user."""


@dataclass
class TextBlock:
    page_no: int
    bbox: BBox
    text: str


@dataclass
class ParsedPage:
    page_no: int  # 1-based
    width: float
    height: float
    blocks: list[TextBlock] = field(default_factory=list)


def check_signature(head: bytes) -> None:
    if not head.startswith(PDF_SIGNATURE):
        raise PdfValidationError("This file is not a PDF.")


def validate_pdf(
    path: Path,
    *,
    max_bytes: int,
    max_pages: int,
    min_chars_per_page: int = 30,
    min_text_page_ratio: float = 0.2,
) -> int:
    """Check type, size, page count and text layer. Returns the page count."""
    size = path.stat().st_size
    if size > max_bytes:
        raise PdfValidationError(f"The PDF is {size / 1e6:.1f} MB; the limit is {max_bytes / 1e6:.0f} MB.")
    with path.open("rb") as fh:
        check_signature(fh.read(8))
    try:
        doc = pymupdf.open(path)
    except Exception as exc:  # corrupt files raise several exception types
        raise PdfValidationError("The PDF could not be opened; it may be damaged.") from exc
    with doc:
        if doc.needs_pass:
            raise PdfValidationError("The PDF is password-protected.")
        pages = doc.page_count
        if pages == 0:
            raise PdfValidationError("The PDF has no pages.")
        if pages > max_pages:
            raise PdfValidationError(f"The PDF has {pages} pages; the limit is {max_pages}.")
        text_pages = sum(1 for page in doc if len(page.get_text("text").strip()) >= min_chars_per_page)
    if text_pages < max(1, round(pages * min_text_page_ratio)):
        raise PdfValidationError(
            "This PDF has no usable text layer (it looks scanned). "
            "DocLens supports digital PDFs only; OCR is not available."
        )
    return pages


def _block_text(block: dict) -> str:
    lines = []
    for line in block.get("lines", []):
        lines.append("".join(span.get("text", "") for span in line.get("spans", [])))
    return _WS.sub(" ", " ".join(lines)).strip()


def parse_page(page: pymupdf.Page, page_no: int) -> ParsedPage:
    rect = page.rect
    parsed = ParsedPage(page_no=page_no, width=rect.width, height=rect.height)
    data = page.get_text("dict", sort=True)
    for block in data.get("blocks", []):
        if block.get("type") != 0:  # 0 = text, 1 = image
            continue
        text = _block_text(block)
        if not text:
            continue
        x0, y0, x1, y1 = (round(float(v), 2) for v in block["bbox"])
        parsed.blocks.append(TextBlock(page_no=page_no, bbox=(x0, y0, x1, y1), text=text))
    return parsed


def parse_pdf(path: Path) -> list[ParsedPage]:
    with pymupdf.open(path) as doc:
        return [parse_page(page, i + 1) for i, page in enumerate(doc)]
