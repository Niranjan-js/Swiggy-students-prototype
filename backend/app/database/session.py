"""SQLAlchemy engine and session management supporting PostgreSQL and SQLite."""

from __future__ import annotations

import os
import threading
from collections.abc import Callable, Generator
from typing import Any

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from backend.app.config import get_settings


class Base(DeclarativeBase):
    """Declarative base for all NutriCircle ORM models."""


def build_engine(database_url: str | None = None):
    url = database_url or get_settings().database_url
    connect_args: dict[str, Any] = {}
    if url.startswith("sqlite"):
        connect_args["check_same_thread"] = False
        connect_args["timeout"] = 30
    engine = create_engine(url, pool_pre_ping=True, connect_args=connect_args)
    if url.startswith("sqlite"):
        is_memory = url in {"sqlite://", "sqlite:///:memory:"}

        @event.listens_for(engine, "connect")
        def _set_sqlite_pragma(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA busy_timeout=10000")
            if not is_memory:
                cursor.execute("PRAGMA journal_mode=WAL")
            cursor.close()
    return engine


engine = build_engine()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, class_=Session)

_startup_hook: Callable[[], None] | None = None
_runtime_ready = False
_runtime_lock = threading.Lock()


def register_runtime_init_hook(fn: Callable[[], None]) -> None:
    """Register idempotent startup initialization for lazy serverless cold starts."""
    global _startup_hook
    _startup_hook = fn


def mark_runtime_initialized() -> None:
    """Record that startup schema + seed initialization has completed in this worker."""
    global _runtime_ready
    _runtime_ready = True


def _ensure_vercel_runtime_ready() -> None:
    global _runtime_ready
    if _runtime_ready or os.getenv("VERCEL") != "1" or "PYTEST_CURRENT_TEST" in os.environ:
        return
    if _startup_hook is None:
        return
    with _runtime_lock:
        if not _runtime_ready:
            _startup_hook()
            _runtime_ready = True


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a transactional database session."""
    _ensure_vercel_runtime_ready()
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
