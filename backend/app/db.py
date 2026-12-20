"""SQLite tables (SQLModel) and the engine."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from functools import lru_cache
from typing import Any

from sqlalchemy import JSON, Column, event
from sqlalchemy.engine import Engine
from sqlmodel import Field, Session, SQLModel, create_engine

from app.config import get_settings


def utcnow() -> datetime:
    return datetime.now(UTC)


class DocStatus:
    QUEUED = "queued"
    PARSING = "parsing"
    DESCRIBING = "describing"
    INDEXING = "indexing"
    READY = "ready"
    FAILED = "failed"


class Document(SQLModel, table=True):
    id: str = Field(primary_key=True)
    title: str
    filename: str
    sha256: str = Field(index=True)
    num_pages: int = 0
    status: str = DocStatus.QUEUED
    progress: float = 0.0
    error: str | None = None
    created_at: datetime = Field(default_factory=utcnow)
    is_demo: bool = False


class Page(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    document_id: str = Field(index=True)
    page_no: int  # 1-based
    width_pt: float
    height_pt: float
    image_path: str | None = None


class EvidenceBlock(SQLModel, table=True):
    id: str = Field(primary_key=True)  # e.g. d3f9a1c2-p12-b4
    document_id: str = Field(index=True)
    page_no: int
    seq: int = 0  # reading order within the document
    type: str = "text"  # text / table / chart
    text: str
    bboxes: list[list[float]] = Field(default_factory=list, sa_column=Column(JSON))
    crop_path: str | None = None


class VisualStatus:
    PENDING = "pending"  # waiting for a vision call (quota or budget ran out)
    DESCRIBED = "described"  # has an evidence block of type chart
    SKIPPED = "skipped"  # the vision model judged it not informative (photo, logo, ...)
    FAILED = "failed"


class Visual(SQLModel, table=True):
    """A chart candidate and the state of its vision description."""

    id: str = Field(primary_key=True)  # same id as its chart evidence block
    document_id: str = Field(index=True)
    page_no: int
    source: str  # image / drawing
    bbox: list[float] = Field(default_factory=list, sa_column=Column(JSON))
    context: str = ""
    crop_path: str
    status: str = VisualStatus.PENDING
    kind: str | None = None
    description: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    error: str | None = None


class QueryLog(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    document_id: str = Field(index=True)
    question: str
    pipeline: str
    answer_json: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    latency_ms: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    verified: bool = False
    created_at: datetime = Field(default_factory=utcnow)


class LlmUsage(SQLModel, table=True):
    """Live (non-cached) LLM calls per model per quota day."""

    day: str = Field(primary_key=True)
    model_key: str = Field(primary_key=True)
    calls: int = 0


def _sqlite_pragmas(dbapi_conn: Any, _record: Any) -> None:
    """WAL lets readers work while ingestion writes; busy_timeout waits instead of failing."""
    cur = dbapi_conn.cursor()
    cur.execute("PRAGMA journal_mode=WAL")
    cur.execute("PRAGMA busy_timeout=30000")
    cur.close()


@lru_cache
def get_engine() -> Engine:
    settings = get_settings()
    settings.ensure_dirs()
    engine = create_engine(
        f"sqlite:///{settings.db_path.as_posix()}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )
    event.listen(engine, "connect", _sqlite_pragmas)
    SQLModel.metadata.create_all(engine)
    return engine


def get_session() -> Iterator[Session]:
    with Session(get_engine()) as session:
        yield session
