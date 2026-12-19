from pathlib import Path

import pytest

from app.ingest.parse import PdfValidationError, parse_pdf, validate_pdf
from tests.conftest import LAYOUT


def test_text_blocks_have_boxes_inside_their_placed_rect(text_pdf: Path) -> None:
    pages = parse_pdf(text_pdf)
    assert [p.page_no for p in pages] == [1, 2]
    assert (pages[0].width, pages[0].height) == (595, 842)

    for page_no, rect, text in LAYOUT:
        page = pages[page_no - 1]
        matches = [b for b in page.blocks if text[:40] in b.text]
        assert len(matches) == 1, f"paragraph not found as one block: {text[:40]}"
        x0, y0, x1, y1 = matches[0].bbox
        tol = 2.0
        assert rect[0] - tol <= x0 < x1 <= rect[2] + tol
        assert rect[1] - tol <= y0 < y1 <= rect[3] + tol
        assert 0 <= x0 and x1 <= page.width and 0 <= y0 and y1 <= page.height


def test_blocks_come_in_reading_order(text_pdf: Path) -> None:
    page1 = parse_pdf(text_pdf)[0]
    tops = [b.bbox[1] for b in page1.blocks]
    assert tops == sorted(tops)


def test_validate_accepts_digital_pdf(text_pdf: Path) -> None:
    assert validate_pdf(text_pdf, max_bytes=10_000_000, max_pages=300) == 2


def test_validate_rejects_scanned_pdf(scanned_pdf: Path) -> None:
    with pytest.raises(PdfValidationError, match="scanned"):
        validate_pdf(scanned_pdf, max_bytes=10_000_000, max_pages=300)


def test_validate_rejects_non_pdf(tmp_path: Path) -> None:
    fake = tmp_path / "notes.pdf"
    fake.write_bytes(b"hello, this is not a pdf")
    with pytest.raises(PdfValidationError, match="not a PDF"):
        validate_pdf(fake, max_bytes=10_000_000, max_pages=300)


def test_validate_rejects_too_many_pages(text_pdf: Path) -> None:
    with pytest.raises(PdfValidationError, match="limit is 1"):
        validate_pdf(text_pdf, max_bytes=10_000_000, max_pages=1)


def test_validate_rejects_too_large(text_pdf: Path) -> None:
    with pytest.raises(PdfValidationError, match="MB"):
        validate_pdf(text_pdf, max_bytes=10, max_pages=300)
