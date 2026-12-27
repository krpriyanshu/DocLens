"""Rules of the public demo: saved example answers, live-question limits, no uploads."""

from __future__ import annotations

import json
import threading
from collections import Counter
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import Request
from pydantic import BaseModel

from app.answer.schema import QueryResponse
from app.config import Settings, get_settings

ANSWERS_FILE = "answers.json"


class ExampleQuestion(BaseModel):
    question: str
    kind: str  # the benchmark's question type, e.g. "chart"


class LiveLimitError(Exception):
    """The visitor, or the whole demo, has used today's live questions."""


class LiveQuestionLimiter:
    """Counts live questions per visitor and in total, per quota day.

    Kept in memory only, so visitor addresses are never written to disk or logs. A restart
    clears the counts; the per-model daily limits and the providers' own free quotas still hold.
    """

    def __init__(self, total: int, per_visitor: int, timezone: str) -> None:
        self._total, self._per_visitor = total, per_visitor
        self._tz = ZoneInfo(timezone)
        self._lock = threading.Lock()
        self._day = ""
        self._used: Counter[str] = Counter()

    def today(self) -> str:
        return datetime.now(self._tz).date().isoformat()

    def reserve(self, visitor: str) -> str:
        """Take one live question before answering. Returns the day, for `release`."""
        with self._lock:
            day = self.today()
            if day != self._day:
                self._day = day
                self._used.clear()
            if self._used.total() >= self._total:
                raise LiveLimitError(
                    f"The demo has used today's {self._total} live questions. "
                    "The example questions still work; please come back tomorrow for your own."
                )
            if self._used[visitor] >= self._per_visitor:
                raise LiveLimitError(
                    f"You have used your {self._per_visitor} live questions for today. "
                    "The example questions still work."
                )
            self._used[visitor] += 1
            return day

    def release(self, visitor: str, day: str) -> None:
        """Give the question back: it was answered from the cache or no model was available."""
        with self._lock:
            if day == self._day and self._used[visitor] > 0:
                self._used[visitor] -= 1


@lru_cache
def get_limiter() -> LiveQuestionLimiter:
    s = get_settings()
    return LiveQuestionLimiter(
        s.public_live_questions_per_day, s.public_live_questions_per_ip, s.quota_timezone
    )


def visitor_of(request: Request, settings: Settings) -> str:
    """The visitor's address; behind a host's proxy it is in the header the host sets."""
    if settings.client_ip_header:
        value = request.headers.get(settings.client_ip_header, "").strip()
        if value:
            return value
    return request.client.host if request.client else "unknown"


@lru_cache(maxsize=1)
def _load_answers(path: Path) -> dict[str, list[dict]]:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _examples(settings: Settings, document_id: str) -> list[dict]:
    return _load_answers(settings.data_path / ANSWERS_FILE).get(document_id, [])


def example_questions(settings: Settings, document_id: str) -> list[ExampleQuestion]:
    return [ExampleQuestion(question=e["question"], kind=e["kind"]) for e in _examples(settings, document_id)]


def _normal(question: str) -> str:
    return " ".join(question.split()).casefold()


def saved_answer(settings: Settings, document_id: str, question: str, pipeline: str) -> QueryResponse | None:
    """The stored answer to an example question: needs no model, no search and no quota."""
    for example in _examples(settings, document_id):
        if _normal(example["question"]) == _normal(question) and pipeline in example["answers"]:
            return QueryResponse.model_validate(example["answers"][pipeline])
    return None
