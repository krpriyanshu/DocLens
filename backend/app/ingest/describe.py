"""Describe pending chart regions with a vision model, in page batches, within a call budget.

Cached descriptions replay for free, so re-running only spends quota on regions that were
never described. When the live-call budget or the free quota runs out, the remaining
regions stay `pending` for the next run (scripts/describe_pending.py).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from itertools import groupby
from pathlib import Path

from pydantic import BaseModel, ConfigDict, ValidationError
from sqlmodel import Session, select

from app.db import EvidenceBlock, Visual, VisualStatus
from app.llm.client import LLMClient, LLMError, OfflineCacheMissError, QuotaExhaustedError
from app.llm.prompts import VISION_SYSTEM, build_vision_prompt

log = logging.getLogger(__name__)
NOT_INFORMATIVE = {"photo", "logo", "qr_code"}


class FigureValue(BaseModel):
    model_config = ConfigDict(extra="ignore")
    label: str
    value: str | int | float
    unit: str | None = ""


class Figure(BaseModel):
    model_config = ConfigDict(extra="ignore")
    index: int
    kind: str
    informative: bool
    title: str = ""
    summary: str = ""
    values: list[FigureValue] = []


class VisionResult(BaseModel):
    model_config = ConfigDict(extra="ignore")
    figures: list[Figure]


@dataclass
class DescribeReport:
    live_calls: int = 0
    cached_calls: int = 0
    described: int = 0
    skipped: int = 0
    failed: int = 0
    pending: int = 0
    stopped: str = ""
    new_blocks: list[EvidenceBlock] = field(default_factory=list)


def figure_text(fig: Figure, page_no: int) -> str:
    kind = fig.kind.replace("_", " ")
    lines = [f"Figure on page {page_no} ({kind}): {fig.title}".rstrip(": "), fig.summary.strip()]
    if fig.values:
        values = []
        for v in fig.values:
            unit = f" {v.unit}" if v.unit and str(v.unit) not in str(v.value) else ""
            values.append(f"{v.label}: {v.value}{unit}")
        lines.append("Values: " + "; ".join(values))
    return "\n".join(line for line in lines if line)


def _apply(session: Session, visual: Visual, fig: Figure | None, report: DescribeReport) -> None:
    if fig is None:
        visual.status, visual.error = VisualStatus.FAILED, "no description returned for this image"
        report.failed += 1
    elif not fig.informative or fig.kind in NOT_INFORMATIVE:
        visual.status, visual.kind = VisualStatus.SKIPPED, fig.kind
        visual.description = fig.model_dump()
        report.skipped += 1
    else:
        visual.status, visual.kind = VisualStatus.DESCRIBED, fig.kind
        visual.description = fig.model_dump()
        block = EvidenceBlock(
            id=visual.id,
            document_id=visual.document_id,
            page_no=visual.page_no,
            seq=100_000 + visual.page_no,
            type="chart",
            text=figure_text(fig, visual.page_no),
            bboxes=[list(visual.bbox)],
            crop_path=visual.crop_path,
        )
        session.merge(block)
        report.new_blocks.append(block)
        report.described += 1
    session.add(visual)


def describe_pending(
    session: Session,
    llm: LLMClient,
    document_id: str,
    headings: dict[int, str],
    max_live_calls: int,
    regions_per_call: int,
) -> DescribeReport:
    report = DescribeReport()
    pending = session.exec(
        select(Visual)
        .where(Visual.document_id == document_id, Visual.status == VisualStatus.PENDING)
        .order_by(Visual.page_no, Visual.id)  # type: ignore[arg-type]
    ).all()
    batches: list[list[Visual]] = []
    for _, group in groupby(pending, key=lambda v: v.page_no):
        items = list(group)
        batches += [items[i : i + regions_per_call] for i in range(0, len(items), regions_per_call)]

    for n, batch in enumerate(batches):
        page_no = batch[0].page_no
        images = [Path(v.crop_path).read_bytes() for v in batch]
        prompt = build_vision_prompt(page_no, headings.get(page_no, ""), [v.context for v in batch])
        cache_only = report.live_calls >= max_live_calls
        try:
            response = llm.vision(VISION_SYSTEM, prompt, images, offline=cache_only)
        except OfflineCacheMissError:
            if cache_only:
                continue  # budget used up: leave pending, but keep replaying cached batches
            report.stopped = "offline mode and not cached"
            break
        except QuotaExhaustedError as exc:
            report.stopped = str(exc)
            break
        except LLMError as exc:
            for v in batch:
                v.status, v.error = VisualStatus.FAILED, str(exc)[:300]
                session.add(v)
            session.commit()  # never hold SQLite's write lock across the next LLM call
            report.failed += len(batch)
            continue
        if response.cached:
            report.cached_calls += 1
        else:
            report.live_calls += 1
        try:
            result = VisionResult.model_validate_json(response.text)
        except ValidationError as exc:
            log.warning("vision result for page %d did not match the schema: %s", page_no, exc)
            for v in batch:
                v.status, v.error = VisualStatus.FAILED, "vision JSON did not match the schema"
                session.add(v)
            session.commit()  # never hold SQLite's write lock across the next LLM call
            report.failed += len(batch)
            continue
        by_index = {f.index: f for f in result.figures}
        for i, visual in enumerate(batch, start=1):
            _apply(session, visual, by_index.get(i), report)
        session.commit()
        log.info(
            "described page %d (%d/%d batches, cached=%s)", page_no, n + 1, len(batches), response.cached
        )

    session.commit()
    report.pending = len(
        session.exec(
            select(Visual.id).where(Visual.document_id == document_id, Visual.status == VisualStatus.PENDING)
        ).all()
    )
    if report.pending and not report.stopped:
        report.stopped = f"live-call budget of {max_live_calls} reached"
    return report
