"""Shared fixtures: isolated data dir, fake embedder, fixture PDFs, fake LLM provider."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import numpy as np
import pymupdf
import pytest

from app.config import get_settings
from app.db import get_engine
from app.llm.providers import ProviderError, RawResult
from app.retrieval import bm25, vector
from app.retrieval.embed import set_embedder

PARA_1 = (
    "Revenue from operations grew strongly this year, driven by higher volumes in the "
    "domestic consumer segment and better price realisation across all regions."
)
PARA_2 = (
    "Operating margin declined because raw material costs rose sharply in the second "
    "half, and the company chose not to pass the full increase on to customers."
)
PARA_3 = "The board recommends a final dividend for shareholders, subject to approval at the AGM."
PARA_4 = "Employee headcount increased across manufacturing plants and research centres."

# Where each paragraph is placed (PDF points, top-left origin): (page_no, rect, text).
LAYOUT = [
    (1, (72, 72, 520, 160), PARA_1),
    (1, (72, 300, 520, 390), PARA_2),
    (1, (72, 600, 520, 660), PARA_3),
    (2, (72, 100, 520, 170), PARA_4),
]


class FakeEmbedder:
    """Hashed bag of words: deterministic, offline, and similar texts get similar vectors."""

    dims = 128

    def _vec(self, text: str) -> list[float]:
        v = np.zeros(self.dims, dtype=np.float32)
        for word in re.findall(r"[a-z0-9]+", text.lower()):
            v[int(hashlib.md5(word.encode()).hexdigest(), 16) % self.dims] += 1.0
        norm = np.linalg.norm(v)
        return (v / norm if norm else v).tolist()

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._vec(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vec(text)


class FakeProvider:
    """Scripted provider. Each item in `script` is a RawResult or a ProviderError."""

    name = "fake"

    def __init__(
        self, script: list[RawResult | ProviderError] | None = None, default: RawResult | None = None
    ):
        self.script = list(script or [])
        self.default = default
        self.calls: list[dict] = []

    def available(self) -> bool:
        return True

    def call(self, model, system, prompt, images, json_mode, max_tokens, temperature) -> RawResult:
        self.calls.append({"model": model, "prompt": prompt})
        item = self.script.pop(0) if self.script else self.default
        if item is None:
            raise AssertionError("FakeProvider has no scripted response left")
        if isinstance(item, ProviderError):
            raise item
        return item


def ok_json(payload: dict) -> RawResult:
    return RawResult(
        json.dumps(payload), input_tokens=100, output_tokens=20, finish="stop", finish_detail="STOP"
    )


def make_text_pdf(path: Path) -> Path:
    doc = pymupdf.open()
    for _ in range(2):
        doc.new_page(width=595, height=842)
    for page_no, rect, text in LAYOUT:
        leftover = doc[page_no - 1].insert_textbox(pymupdf.Rect(*rect), text, fontsize=11)
        assert leftover >= 0, "fixture text did not fit its box"
    doc.save(path)
    doc.close()
    return path


def make_scanned_pdf(path: Path) -> Path:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.draw_rect(pymupdf.Rect(50, 50, 545, 792), color=(0, 0, 0), fill=(0.8, 0.8, 0.8))
    doc.save(path)
    doc.close()
    return path


# Multimodal fixture: positions in PDF points (top-left origin).
MM_PARAGRAPH_RECT = (72, 72, 520, 140)
MM_TABLE_RECT = (72, 180, 472, 300)  # 4 rows x 3 columns, drawn with grid lines
MM_TABLE_ROWS = [
    ["Segment", "FY2025", "FY2026"],
    ["Financial services", "100", "120"],
    ["Retail", "80", "95"],
    ["Energy", "60", "70"],
]
MM_CHART_BARS = [
    ((100, 450, 150, 600), "FS"),
    ((200, 490, 250, 600), "Retail"),
    ((300, 520, 350, 600), "Energy"),
]
MM_PHOTO_RECT = (72, 72, 372, 297)  # page 2: a noisy raster image (photo-like)
MM_QUOTE_RECT = (72, 400, 520, 520)  # page 2: a bordered text box (a quote)


def make_multimodal_pdf(path: Path) -> Path:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_textbox(pymupdf.Rect(*MM_PARAGRAPH_RECT), PARA_1, fontsize=11)

    x0, y0, x1, y1 = MM_TABLE_RECT
    row_h = (y1 - y0) / len(MM_TABLE_ROWS)
    col_w = (x1 - x0) / 3
    for r in range(len(MM_TABLE_ROWS) + 1):
        page.draw_line((x0, y0 + r * row_h), (x1, y0 + r * row_h))
    for c in range(4):
        page.draw_line((x0 + c * col_w, y0), (x0 + c * col_w, y1))
    for r, row in enumerate(MM_TABLE_ROWS):
        for c, text in enumerate(row):
            page.insert_text((x0 + c * col_w + 4, y0 + r * row_h + 19), text, fontsize=10)

    page.draw_line((90, 600), (370, 600))  # x axis
    page.draw_line((90, 430), (90, 600))  # y axis
    for (bx0, by0, bx1, by1), label in MM_CHART_BARS:
        page.draw_rect(pymupdf.Rect(bx0, by0, bx1, by1), color=None, fill=(0.2, 0.4, 0.8))
        page.insert_text((bx0, 614), label, fontsize=8)

    page2 = doc.new_page(width=595, height=842)
    rng = np.random.default_rng(0)
    noise = rng.integers(0, 255, size=(150, 200, 3), dtype=np.uint8)
    pix = pymupdf.Pixmap(pymupdf.csRGB, 200, 150, noise.tobytes(), False)
    page2.insert_image(pymupdf.Rect(*MM_PHOTO_RECT), pixmap=pix)
    page2.draw_rect(pymupdf.Rect(*MM_QUOTE_RECT), color=(0.6, 0.5, 0.2), width=1.5)
    quote = (
        "Infosys has been a great partner in bringing AI solutions to our customer support teams. "
        "The impact we are seeing is tremendous and we are well positioned to scale adoption. "
    ) * 2
    page2.insert_textbox(pymupdf.Rect(*MM_QUOTE_RECT) + (10, 10, -10, -10), quote, fontsize=11)
    page2.insert_textbox(pymupdf.Rect(72, 600, 520, 700), PARA_4, fontsize=11)
    doc.save(path)
    doc.close()
    return path


@pytest.fixture
def multimodal_pdf(tmp_path: Path) -> Path:
    return make_multimodal_pdf(tmp_path / "multimodal.pdf")


CHART_FIGURE = {
    "index": 1,
    "kind": "bar_chart",
    "informative": True,
    "title": "Revenue by segment",
    "summary": "Bar chart of revenue by segment; Financial services is largest.",
    "values": [
        {"label": "FS", "value": "150", "unit": "crore"},
        {"label": "Retail", "value": "110", "unit": "crore"},
        {"label": "Energy", "value": "80", "unit": "crore"},
    ],
}


@pytest.fixture
def text_pdf(tmp_path: Path) -> Path:
    return make_text_pdf(tmp_path / "report.pdf")


@pytest.fixture
def scanned_pdf(tmp_path: Path) -> Path:
    return make_scanned_pdf(tmp_path / "scanned.pdf")


@pytest.fixture(autouse=True)
def no_real_keys(monkeypatch: pytest.MonkeyPatch):
    """Tests never see the developer's real API keys (env vars win over backend/.env)."""
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("GROQ_API_KEY", "")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Point settings at a temporary data dir and use fake models and embeddings."""
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ANSWER_MODELS", "fake:m1,fake:m2")
    monkeypatch.setenv("VISION_MODELS", "fake:v1")
    monkeypatch.setenv("DAILY_CALL_LIMITS", "")
    monkeypatch.setenv("DEFAULT_DAILY_LIMIT", "50")
    monkeypatch.setenv("LLM_OFFLINE", "0")
    monkeypatch.setenv("PUBLIC_MODE", "0")
    monkeypatch.setenv("EVAL_CALL_INTERVAL_S", "0")
    get_settings.cache_clear()
    get_engine.cache_clear()
    vector.reset_client()
    bm25.invalidate()
    set_embedder(FakeEmbedder())
    yield get_settings()
    set_embedder(None)
    vector.reset_client()
    bm25.invalidate()
    get_engine.cache_clear()
    get_settings.cache_clear()
