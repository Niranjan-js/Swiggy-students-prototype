"""P0 infrastructure, PostgreSQL compatibility, Redis fallback, and cross-worker WebSocket tests."""

from __future__ import annotations

import asyncio
from datetime import datetime
from unittest.mock import MagicMock

import pytest
from sqlalchemy.dialects import postgresql

from backend.app.config import Settings
from backend.app.database.migrations import run_schema_migrations
from backend.app.database.seed import seed_database
from backend.app.database.session import Base
from backend.app.models.entities import FoodItem, FoodNutrition, ensure_utc
from backend.app.services.cache_pubsub import CacheAndRateStore
from backend.app.services.ws_manager import CircleConnectionManager
from backend.tests.conftest import _resolve_test_db_url, register_user


@pytest.mark.unit
def test_postgres_ddl_compilation_jsonb_and_utc_helpers():
    dialect = postgresql.dialect()
    # Confirm JSONB compilation for options, food_stalls, and ingredients
    polls_ddl = str(Base.metadata.tables["polls"].c.options.type.compile(dialect=dialect))
    events_ddl = str(Base.metadata.tables["events"].c.food_stalls.type.compile(dialect=dialect))
    items_ddl = str(Base.metadata.tables["food_items"].c.ingredients.type.compile(dialect=dialect))
    assert "JSONB" in polls_ddl.upper()
    assert "JSONB" in events_ddl.upper()
    assert "JSONB" in items_ddl.upper()

    # Confirm case-insensitive email index exists
    user_indexes = {idx.name for idx in Base.metadata.tables["users"].indexes}
    assert "ix_users_email_lower" in user_indexes

    # Confirm naive SQLite datetime coerces safely to tz-aware UTC
    naive = datetime(2026, 12, 4, 9, 0, 0)
    aware = ensure_utc(naive)
    assert aware is not None and aware.tzinfo is not None


@pytest.mark.integration
def test_case_insensitive_email_and_idempotent_seed_rerun(client, db_session):
    register_user(client, email="Alice.Student@Campus.edu", full_name="Alice S")
    dup = client.post(
        "/auth/register",
        json={
            "email": "alice.student@campus.edu",
            "full_name": "Alice Duplicate",
            "password": "StrongPass!123",
            "campus": "Main Campus",
        },
    )
    assert dup.status_code == 409

    login_ok = client.post(
        "/auth/login",
        json={"email": "  ALICE.STUDENT@CAMPUS.EDU ", "password": "StrongPass!123"},
    )
    assert login_ok.status_code == 200

    # Re-run full seed (including demand history) and schema migrations idempotently
    first = seed_database(db_session, include_demand_history=True)
    second = seed_database(db_session, include_demand_history=True)
    assert second == {"food_items_added": 0, "circles_added": 0, "demand_history_added": 0}
    assert first["demand_history_added"] >= 1000
    assert db_session.query(FoodItem).count() == db_session.query(FoodNutrition).count()

    re_mig = run_schema_migrations(db_session.get_bind())
    assert isinstance(re_mig, list)


@pytest.mark.unit
def test_test_database_url_safety_guard(monkeypatch):
    monkeypatch.setenv("TEST_DATABASE_URL", "postgresql+psycopg://u:p@localhost:5432/nutricircle")
    with pytest.raises(RuntimeError):
        _resolve_test_db_url()

    monkeypatch.setenv("TEST_DATABASE_URL", "postgresql+psycopg://u:p@localhost:5432/nutricircle_test")
    assert _resolve_test_db_url().endswith("nutricircle_test")


@pytest.mark.unit
def test_cache_and_quota_in_memory_fallback_when_redis_down():
    store = CacheAndRateStore(redis_url="redis://127.0.0.1:6399/9")
    assert store.backend_name == "in_memory"
    assert store.ping() is False

    assert store.allow_rate("u1:login", 2, 60) is True
    assert store.allow_rate("u1:login", 2, 60) is True
    assert store.allow_rate("u1:login", 2, 60) is False

    store.set_json("summary:1", {"ok": True}, ttl_seconds=60)
    assert store.get_json("summary:1") == {"ok": True}

    ok1, c1 = store.consume_daily_quota("gemini", "u1", 2)
    ok2, c2 = store.consume_daily_quota("gemini", "u1", 2)
    ok3, c3 = store.consume_daily_quota("gemini", "u1", 2)
    assert (ok1, c1) == (True, 1)
    assert (ok2, c2) == (True, 2)
    assert (ok3, c3) == (False, 3)


@pytest.mark.integration
def test_cross_worker_websocket_pubsub_fanout():
    async def _run():
        worker_a = CircleConnectionManager(redis_url="")
        worker_b = CircleConnectionManager(redis_url="")
        workers = [worker_a, worker_b]

        async def _relay(_channel: str, envelope: dict):
            for w in workers:
                await w.handle_remote_envelope(envelope)

        worker_a.set_external_publisher(_relay)
        worker_b.set_external_publisher(_relay)

        sent_a: list[dict] = []
        sent_b: list[dict] = []

        async def make_ws(sink: list[dict]):
            ws = MagicMock()

            async def _accept():
                return None

            async def _send_json(data: dict):
                sink.append(data)

            ws.accept = _accept
            ws.send_json = _send_json
            return ws

        ws_a = await make_ws(sent_a)
        ws_b = await make_ws(sent_b)
        await worker_a.connect("circle_veggie", ws_a)
        await worker_b.connect("circle_veggie", ws_b)

        await worker_a.broadcast("circle_veggie", {"type": "chat_message", "data": {"content": "Hello across workers"}})
        assert len(sent_a) == 1
        assert len(sent_b) == 1
        assert sent_b[0]["data"]["content"] == "Hello across workers"

    asyncio.run(_run())


@pytest.mark.unit
def test_production_rejects_local_dev_jwt_secret():
    s = Settings(app_env="production", jwt_secret_key="local-dev-nutricircle-jwt-secret-9b7e2f4a8c1d6e0f3a5b7c9d2e4f6a8b")
    with pytest.raises(RuntimeError):
        s.validate_runtime_security()


@pytest.mark.integration
def test_health_endpoint_reports_dependency_backends(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["database_ok"] is True
    assert body["cache_backend"] in ("redis", "in_memory")
    assert "ai_mode" in body
    assert "swiggy_mcp_mode" in body
