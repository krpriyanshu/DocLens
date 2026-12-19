"""Detect tables (PyMuPDF find_tables) and chart candidates (images, vector drawings).

Tables become evidence from their extracted cell text: no vision call is needed.
Chart candidates pass cheap local filters (colour count, text and image coverage)
so that photos, portraits and text boxes never reach the vision model.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pymupdf

from app.ingest.chart_context import (
    ContextSettings,
    attach_labels,
    describe_context,
    headings_above,
    text_lines,
)
from app.ingest.chunk import estimate_tokens
from app.ingest.parse import BBox


@dataclass
class VisualSettings:
    min_width: float = 100.0
    min_height: float = 50.0  # wide, flat bar charts (Infosys p36 segments: 503 x 69 pt)
    min_area: float = 8000.0
    min_page_fraction: float = 0.01  # 2% missed small charts on two-page spreads (Infosys p27)
    max_page_fraction: float = 0.7
    max_colors: int = 2000  # at 40 DPI; photos have thousands of distinct colours
    max_text_coverage: float = 0.35  # text boxes and quotes are mostly text
    max_image_coverage: float = 0.5  # frames drawn around photos
    max_table_overlap: float = 0.5
    repeated_image_pages: int = 3  # an image on more pages than this is a logo or decoration
    crop_margin: tuple[float, float, float, float] = (20.0, 50.0, 20.0, 60.0)  # left, top, right, bottom
    context_chars: int = 700
    context: ContextSettings = field(default_factory=ContextSettings)


@dataclass
class TableRegion:
    page_no: int
    bbox: BBox
    title: str
    parts: list[tuple[str, BBox]] = field(default_factory=list)  # (text, bbox) chunks


@dataclass
class ChartRegion:
    page_no: int
    bbox: BBox  # region shown and highlighted (includes title/legend margin)
    source: str  # "image" or "drawing"
    context: str  # headings above and text inside the region, given to the vision model


def _box(rect: pymupdf.Rect) -> BBox:
    return (round(rect.x0, 2), round(rect.y0, 2), round(rect.x1, 2), round(rect.y1, 2))


def _coverage(rect: pymupdf.Rect, boxes: list[pymupdf.Rect]) -> float:
    if rect.is_empty:
        return 0.0
    covered = sum((rect & b).get_area() for b in boxes)
    return min(1.0, covered / max(1.0, rect.get_area()))


def _cell(value: object) -> str:
    return " ".join(str(value).split()) if value is not None else ""


def _title_above(page: pymupdf.Page, rect: pymupdf.Rect, gap: float = 45.0) -> str:
    best = ""
    best_dist = gap
    for x0, _y0, x1, y1, text, *_ in page.get_text("blocks"):
        dist = rect.y0 - y1
        overlaps = min(x1, rect.x1) - max(x0, rect.x0) > 0
        if 0 <= dist <= best_dist and overlaps and text.strip():
            best, best_dist = " ".join(text.split())[:150], dist
    return best


def detect_tables(page: pymupdf.Page, page_no: int, max_tokens: int) -> list[TableRegion]:
    regions: list[TableRegion] = []
    for table in page.find_tables().tables:
        rows = table.extract()
        if table.row_count < 2 or table.col_count < 2:
            continue
        if sum(1 for row in rows for c in row if _cell(c)) < 4:
            continue
        rect = pymupdf.Rect(table.bbox)
        title = _title_above(page, rect)
        lines = ["| " + " | ".join(_cell(c) for c in row) + " |" for row in rows]
        row_boxes = [pymupdf.Rect(r.bbox) for r in table.rows] if len(table.rows) == len(rows) else []
        header = f"Table on page {page_no}" + (f": {title}" if title else "")
        region = TableRegion(page_no=page_no, bbox=_box(rect), title=title)

        # Split long tables by rows, repeating the column header row in every part.
        start = 0
        while start < len(lines):
            part = [lines[0]] if start > 0 else []
            end = start
            while end < len(lines) and estimate_tokens("\n".join([header, *part, lines[end]])) <= max_tokens:
                part.append(lines[end])
                end += 1
            if end == start:  # a single over-long row still goes in, alone
                part.append(lines[end])
                end += 1
            if row_boxes:
                part_rect = pymupdf.Rect(row_boxes[start])
                for rb in row_boxes[start:end]:
                    part_rect |= rb
            else:
                part_rect = rect
            region.parts.append(("\n".join([header, *part]), _box(part_rect)))
            start = end
        regions.append(region)
    return regions


def repeated_image_xrefs(doc: pymupdf.Document, max_pages: int) -> set[int]:
    pages_by_xref: dict[int, set[int]] = {}
    for page in doc:
        for info in page.get_image_info(xrefs=True):
            pages_by_xref.setdefault(info["xref"], set()).add(page.number)
    return {x for x, pages in pages_by_xref.items() if len(pages) > max_pages}


def detect_charts(
    page: pymupdf.Page,
    page_no: int,
    table_boxes: list[BBox],
    skip_xrefs: set[int],
    cfg: VisualSettings,
) -> list[ChartRegion]:
    page_rect = page.rect
    area = page_rect.get_area()
    words = [pymupdf.Rect(w[:4]) for w in page.get_text("words")]
    images = [pymupdf.Rect(i["bbox"]) & page_rect for i in page.get_image_info()]
    tables = [pymupdf.Rect(b) for b in table_boxes]

    candidates: list[tuple[str, pymupdf.Rect]] = []
    for info in page.get_image_info(xrefs=True):
        if info.get("xref") in skip_xrefs:
            continue
        candidates.append(("image", pymupdf.Rect(info["bbox"]) & page_rect))
    try:
        clusters = page.cluster_drawings()
    except Exception:  # very unusual drawing commands
        clusters = []
    candidates += [("drawing", pymupdf.Rect(r) & page_rect) for r in clusters]

    kept: list[tuple[str, pymupdf.Rect]] = []
    for source, rect in candidates:
        if rect.width < cfg.min_width or rect.height < cfg.min_height or rect.get_area() < cfg.min_area:
            continue
        if not cfg.min_page_fraction * area <= rect.get_area() <= cfg.max_page_fraction * area:
            continue
        if any((rect & t).get_area() > cfg.max_table_overlap * rect.get_area() for t in tables):
            continue
        if _coverage(rect, words) >= cfg.max_text_coverage:
            continue
        if source == "drawing" and _coverage(rect, images) >= cfg.max_image_coverage:
            continue
        if page.get_pixmap(dpi=40, clip=rect).color_count() > cfg.max_colors:
            continue
        # Drop near-duplicates (an image and the drawing around it): keep the larger one.
        dup = next(
            (k for k in kept if (k[1] & rect).get_area() > 0.6 * min(k[1].get_area(), rect.get_area())), None
        )
        if dup is not None:
            if rect.get_area() > dup[1].get_area():
                kept[kept.index(dup)] = (source, rect)
            continue
        kept.append((source, rect))

    kept.sort(key=lambda k: (k[1].y0, k[1].x0))
    lines = text_lines(page)
    grown = attach_labels([rect for _, rect in kept], lines, cfg.context)
    regions = []
    ml, mt, mr, mb = cfg.crop_margin
    for (source, rect), big in zip(kept, grown, strict=True):
        crop = pymupdf.Rect(big.x0 - ml, big.y0 - mt, big.x1 + mr, big.y1 + mb) & page_rect
        inside = " ".join(page.get_text("text", clip=crop).split())
        context = describe_context(headings_above(rect, lines, cfg.context), inside, cfg.context_chars)
        regions.append(ChartRegion(page_no=page_no, bbox=_box(crop), source=source, context=context))
    return regions


def render_crop(page: pymupdf.Page, bbox: BBox, dpi: int) -> bytes:
    return page.get_pixmap(dpi=dpi, clip=pymupdf.Rect(bbox)).tobytes("png")


def page_heading(page: pymupdf.Page) -> str:
    """The largest-font line near the top of the page, used as context for the vision model."""
    best, size = "", 0.0
    for block in page.get_text("dict").get("blocks", []):
        for line in block.get("lines", []):
            spans = line.get("spans", [])
            if not spans or line["bbox"][1] > page.rect.height * 0.3:
                continue
            text = " ".join("".join(s["text"] for s in spans).split())
            span_size = max(s["size"] for s in spans)
            if text and span_size > size:
                best, size = text[:120], span_size
    return best
