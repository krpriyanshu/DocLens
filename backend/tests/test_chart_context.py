from pathlib import Path

import pymupdf

from app.ingest.chart_context import ContextSettings, Line, attach_labels, headings_above
from app.ingest.visuals import VisualSettings, detect_charts, detect_tables

R = pymupdf.Rect
CFG = ContextSettings()


def test_donut_labels_outside_the_ring_join_the_region() -> None:
    ring = R(220, 300, 380, 440)
    lines = [
        Line(R(100, 320, 178, 332), "Mutual Funds"),  # 42 pt left of the ring
        Line(R(185, 320, 215, 332), "21.73%"),
        Line(R(430, 400, 520, 412), "Insurance Companies"),  # 50 pt right
        Line(R(60, 600, 400, 612), "A long paragraph line well below the chart about something else"),
    ]
    (grown,) = attach_labels([ring], lines, CFG)
    assert grown.x0 <= 100 and grown.x1 >= 520
    assert grown.y1 < 600


def test_side_by_side_charts_keep_their_own_labels() -> None:
    left, right = R(50, 200, 260, 260), R(320, 200, 530, 260)
    lines = [Line(R(265, 215, 290, 225), "0.0%"), Line(R(300, 215, 318, 225), "48.0%")]
    grown_left, grown_right = attach_labels([left, right], lines, CFG)
    assert grown_left.x1 == 290  # took the label next to it
    assert grown_right.x0 == 300  # the other label is closer to the right chart
    assert grown_left.x1 < grown_right.x0


def test_headings_above_include_the_section_title() -> None:
    chart = R(320, 392, 530, 470)
    lines = [
        Line(R(45, 334, 90, 346), "Leases"),
        Line(R(45, 362, 120, 374), "Standalone"),
        Line(R(318, 362, 400, 374), "Consolidated"),
        Line(R(45, 100, 300, 112), "Capital expenditure on tangible assets"),  # too far above
        Line(R(320, 480, 400, 490), "2026 Buildings"),  # below
        Line(R(330, 380, 360, 390), "23.0%"),  # a data label above the bar, not a heading
    ]
    assert headings_above(chart, lines, CFG) == ["Leases", "Standalone", "Consolidated"]


def test_detected_region_context_names_the_heading(multimodal_pdf: Path) -> None:
    doc = pymupdf.open(multimodal_pdf)
    page = doc[0]
    page.insert_text((90, 410), "Revenue by segment", fontsize=12)
    tables = [t.bbox for t in detect_tables(page, 1, 400)]
    (chart,) = detect_charts(page, 1, tables, set(), VisualSettings())
    assert chart.context.startswith("Headings above: ")
    assert "Revenue by segment" in chart.context
