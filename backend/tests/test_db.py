"""SQLite runs in WAL mode with a busy timeout, so a reader never fails a background write."""

from sqlalchemy import text

from app.db import get_engine


def test_sqlite_uses_wal_and_busy_timeout() -> None:
    with get_engine().connect() as conn:
        assert conn.execute(text("PRAGMA journal_mode")).scalar() == "wal"
        assert conn.execute(text("PRAGMA busy_timeout")).scalar() == 30000
