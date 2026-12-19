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


@pytest.fixture
def text_pdf(tmp_path: Path) -> Path:
    return make_text_pdf(tmp_path / "report.pdf")


@pytest.fixture
def scanned_pdf(tmp_path: Path) -> Path:
    return make_scanned_pdf(tmp_path / "scanned.pdf")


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
