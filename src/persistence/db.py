"""SQLAlchemy engine + connection helpers.

PRAGMAs (`foreign_keys=ON`, `journal_mode=WAL`) applied on every connection via
a SQLAlchemy event listener, per Architecture §7.5.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import Connection, Engine, create_engine, event

from src import config

_engine: Engine | None = None


def _db_url(db_path: Path) -> str:
    # sqlite+pysqlite accepts forward slashes on all platforms.
    return f"sqlite:///{db_path.as_posix()}"


def _apply_sqlite_pragmas(dbapi_connection, connection_record) -> None:  # noqa: ARG001
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys = ON;")
        cursor.execute("PRAGMA journal_mode = WAL;")
    finally:
        cursor.close()


def get_engine() -> Engine:
    """Return the process-wide singleton engine, creating it on first call."""
    global _engine
    if _engine is not None:
        return _engine
    db_path = Path(config.settings.db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(
        _db_url(db_path),
        future=True,
        # check_same_thread=False lets Streamlit reruns share the engine.
        connect_args={"check_same_thread": False},
    )
    event.listen(engine, "connect", _apply_sqlite_pragmas)
    _engine = engine
    return engine


def reset_engine() -> None:
    """Dispose + drop the singleton. Tests call this between tmp-env fixtures."""
    global _engine
    if _engine is not None:
        _engine.dispose()
    _engine = None


def init_db() -> Engine:
    """Initialise the engine and ensure the db folder exists."""
    return get_engine()


@contextmanager
def get_conn() -> Iterator[Connection]:
    """Yield a transactional connection; commits on clean exit, rolls back on error."""
    engine = get_engine()
    conn = engine.connect()
    trans = conn.begin()
    try:
        yield conn
        trans.commit()
    except Exception:
        trans.rollback()
        raise
    finally:
        conn.close()
