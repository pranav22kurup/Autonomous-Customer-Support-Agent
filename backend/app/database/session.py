from collections.abc import Generator
from typing import Any

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import get_settings


def build_engine(database_url: str | None = None) -> Engine:
    url = database_url or get_settings().database_url
    connect_args: dict[str, Any] = {}
    engine_kwargs: dict[str, Any] = {
        "future": True,
        "pool_pre_ping": True,
    }

    if url.startswith("sqlite"):
        connect_args["check_same_thread"] = False
        connect_args["timeout"] = 30
        # Use StaticPool only for in-memory SQLite databases
        if url in ("sqlite://", "sqlite:///:memory:") or ":memory:" in url:
            engine_kwargs["poolclass"] = StaticPool
        # We manage explicit BEGIN IMMEDIATE in write transactions for SQLite concurrency
        engine_kwargs["connect_args"] = connect_args
    else:
        engine_kwargs["pool_size"] = 10
        engine_kwargs["max_overflow"] = 20
        engine_kwargs["pool_recycle"] = 1800

    engine = create_engine(url, **engine_kwargs)

    if url.startswith("sqlite"):
        @event.listens_for(engine, "connect")
        def _set_sqlite_pragma(dbapi_connection: Any, connection_record: Any) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON;")
            cursor.execute("PRAGMA busy_timeout=30000;")
            if ":memory:" not in url:
                cursor.execute("PRAGMA journal_mode=WAL;")
                cursor.execute("PRAGMA synchronous=NORMAL;")
            cursor.close()

    return engine


engine = build_engine()
SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)


def reconfigure_database(database_url: str) -> Engine:
    """Reconfigure global engine/sessionmaker (used by tests and evaluation runner)."""
    global engine, SessionLocal
    engine.dispose()
    engine = build_engine(database_url)
    SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)
    return engine


def acquire_write_lock(db: Session) -> None:
    """
    Ensure write-lock serialization for SQLite before critical financial checks.
    On PostgreSQL, callers use row-level `SELECT ... FOR UPDATE` on target rows.
    """
    bind = db.get_bind()
    if bind is not None and bind.dialect.name == "sqlite":
        # Close any idle read transaction so BEGIN IMMEDIATE takes a true RESERVED write lock
        if db.in_transaction():
            db.flush()
            db.commit()
        raw_conn = db.connection()
        raw_conn.exec_driver_sql("BEGIN IMMEDIATE")


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
