"""Per-model daily call counter stored in SQLite."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy.engine import Engine
from sqlmodel import Session

from app.db import LlmUsage


class QuotaCounter:
    def __init__(self, engine: Engine, timezone: str) -> None:
        self._engine = engine
        self._tz = ZoneInfo(timezone)

    def today(self) -> str:
        return datetime.now(self._tz).date().isoformat()

    def used(self, model_key: str) -> int:
        with Session(self._engine) as session:
            row = session.get(LlmUsage, (self.today(), model_key))
            return row.calls if row else 0

    def _set(self, model_key: str, calls: int | None = None, add: int = 0) -> None:
        with Session(self._engine) as session:
            day = self.today()
            row = session.get(LlmUsage, (day, model_key)) or LlmUsage(day=day, model_key=model_key)
            row.calls = calls if calls is not None else row.calls + add
            session.add(row)
            session.commit()

    def increment(self, model_key: str) -> None:
        self._set(model_key, add=1)

    def exhaust(self, model_key: str, limit: int) -> None:
        """The provider said the quota is gone: skip this model for the rest of the day."""
        self._set(model_key, calls=max(limit, self.used(model_key)))
