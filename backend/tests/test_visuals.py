from pathlib import Path

import pymupdf

from app.ingest.parse import parse_page
from app.ingest.visuals import VisualSettings, detect_charts, detect_tables, render_crop
from tests.conftest import (
    MM_CHART_BARS,
    MM_PARAGRAPH_RECT,
    MM_TABLE_RECT,
    MM_TABLE_ROWS,
    PARA_1,
)

TOL = 3.0


def _inside(inner, outer, tol=TOL) -> bool:
    return (
        inner[0] >= outer[0] - tol
        and inner[1] >= outer[1] - tol
        and inner[2] <= outer[2] + tol
        and inner[3] <= outer[3] + tol
    )


def test_paragraph_table_and_chart_get_the_right_types_and_boxes(multimodal_pdf: Path) -> None:
    with pymupdf.open(multimodal_pdf) as doc:
        page = doc[0]
        parsed = parse_page(page, 1)
        tables = detect_tables(page, 1, max_tokens=400)
        charts = detect_charts(page, 1, [t.bbox for t in tables], set(), VisualSettings())

    paragraph = [b for b in parsed.blocks if PARA_1[:40] in b.text]
    assert len(paragraph) == 1 and _inside(paragraph[0].bbox, MM_PARAGRAPH_RECT)

    assert len(tables) == 1
    table = tables[0]
    assert _inside(table.bbox, MM_TABLE_RECT) and _inside(MM_TABLE_RECT, table.bbox)
    text = table.parts[0][0]
    for row in MM_TABLE_ROWS:
        assert "| " + " | ".join(row) + " |" in text

    assert len(charts) == 1
    chart = charts[0]
    assert chart.source == "drawing"
    bars = pymupdf.Rect(MM_CHART_BARS[0][0])
    for box, _label in MM_CHART_BARS:
        bars |= pymupdf.Rect(box)
    # the highlighted region covers every bar, and does not swallow the table
    assert _inside(tuple(bars), chart.bbox)
    assert chart.bbox[1] > MM_TABLE_RECT[1]
    assert "Retail" in chart.context


def test_photo_and_text_box_are_not_sent_to_vision(multimodal_pdf: Path) -> None:
    with pymupdf.open(multimodal_pdf) as doc:
        charts = detect_charts(doc[1], 2, [], set(), VisualSettings())
    assert charts == []


def test_long_table_is_split_with_header_repeated(tmp_path: Path) -> None:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    rows = [["Name", "Value"]] + [[f"item {i} with a longer description text", str(i)] for i in range(40)]
    x0, y0, row_h = 72, 60, 18
    for r in range(len(rows) + 1):
        page.draw_line((x0, y0 + r * row_h), (472, y0 + r * row_h))
    for x in (x0, 372, 472):
        page.draw_line((x, y0), (x, y0 + len(rows) * row_h))
    for r, row in enumerate(rows):
        page.insert_text((x0 + 3, y0 + r * row_h + 13), row[0], fontsize=9)
        page.insert_text((375, y0 + r * row_h + 13), row[1], fontsize=9)
    tables = detect_tables(page, 1, max_tokens=120)
    assert len(tables) == 1
    parts = tables[0].parts
    assert len(parts) > 1
    assert all("| Name | Value |" in text for text, _ in parts)
    # each part's box covers only its own rows: boxes go down the page in order
    tops = [box[1] for _, box in parts]
    assert tops == sorted(tops) and len(set(tops)) == len(tops)
    all_values = "\n".join(t for t, _ in parts)
    assert all(f"| {i} |" in all_values for i in range(40))


def test_crop_is_png(multimodal_pdf: Path) -> None:
    with pymupdf.open(multimodal_pdf) as doc:
        png = render_crop(doc[0], (90, 420, 370, 620), dpi=150)
    assert png.startswith(b"\x89PNG")
