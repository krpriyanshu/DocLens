"""GET /api/eval/results: the latest benchmark results.json (written by `python -m eval.run`)."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, HTTPException

from app.config import BACKEND_DIR

router = APIRouter(prefix="/api/eval", tags=["eval"])
RESULTS_PATH = BACKEND_DIR / "eval" / "results" / "results.json"


@router.get("/results")
def eval_results() -> dict[str, Any]:
    if not RESULTS_PATH.exists():
        raise HTTPException(404, "No benchmark results yet. Run: python -m eval.run --all")
    return json.loads(RESULTS_PATH.read_text(encoding="utf-8"))
