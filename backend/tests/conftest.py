"""Pytest fixtures providing isolated SQLite/PostgreSQL test DBs and session-scoped ML artifacts."""

from __future__ import annotations

import os
from collections.abc import Generator
from pathlib import Path
from urllib.parse import urlparse

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

os.environ.setdefault("NUTRICIRCLE_FAST_STARTUP", "1")

import backend.app.database.session as db_session_mod
from backend.app.api.routes_auth_users import auth_rate_limiter
from backend.app.api.routes_nutrition_circles import ai_rate_limiter, ws_rate_limiter
from backend.app.api.routes_orders_events_ml import ai_orch_limiter
from backend.app.database.migrations import run_schema_migrations
from backend.app.database.seed import seed_database
from backend.app.database.session import Base, get_db
from backend.app.main import create_app
from backend.app.models.entities import User
from backend.app.security.auth import create_access_token
from ml.datasets.campus_data import generate_synthetic_campus_demand
from ml.forecasting.engine import train_and_evaluate_forecaster


def _resolve_test_db_url() -> str:
    url = os.getenv("TEST_DATABASE_URL", "").strip()
    if not url:
        return "sqlite://"
    parsed = urlparse(url)
    db_name = parsed.path.lstrip("/")
    if not url.startswith("sqlite") and "test" not in db_name.lower():
        raise RuntimeError(
            f"Safety guard: TEST_DATABASE_URL database '{db_name}' must contain 'test' (e.g., nutricircle_test)."
        )
    return url


@pytest.fixture(scope="session")
def test_engine():
    db_url = _resolve_test_db_url()
    if db_url.startswith("sqlite"):
        engine = create_engine(
            db_url,
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
    else:
        engine = create_engine(db_url, pool_pre_ping=True)
    Base.metadata.create_all(bind=engine)
    return engine


@pytest.fixture(scope="session")
def trained_forecast_fixture(tmp_path_factory):
    """Session-scoped ML training fixture avoiding repeated retraining across test functions."""
    out_dir = tmp_path_factory.mktemp("ml_bundle")
    artifact = out_dir / "session_forecaster.joblib"
    raw = generate_synthetic_campus_demand(num_days=90, seed=7)
    bundle = train_and_evaluate_forecaster(df_raw=raw, test_fraction=0.20, save_path=artifact)
    return {"raw": raw, "artifact": Path(artifact), "bundle": bundle}


@pytest.fixture()
def db_session(test_engine) -> Generator[Session, None, None]:
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine, class_=Session)
    Base.metadata.drop_all(bind=test_engine)
    Base.metadata.create_all(bind=test_engine)
    run_schema_migrations(test_engine)

    orig_session_local = db_session_mod.SessionLocal
    orig_engine = db_session_mod.engine
    db_session_mod.SessionLocal = TestingSessionLocal
    db_session_mod.engine = test_engine
    import backend.app.api.routes_nutrition_circles as rnc
    import backend.app.main as main_mod

    rnc.SessionLocal = TestingSessionLocal
    main_mod.SessionLocal = TestingSessionLocal
    main_mod.engine = test_engine

    session = TestingSessionLocal()
    seed_database(session, include_demand_history=False)
    auth_rate_limiter.reset()
    ai_rate_limiter.reset()
    ws_rate_limiter.reset()
    ai_orch_limiter.reset()
    try:
        yield session
    finally:
        session.close()
        db_session_mod.SessionLocal = orig_session_local
        db_session_mod.engine = orig_engine
        rnc.SessionLocal = orig_session_local
        main_mod.SessionLocal = orig_session_local
        main_mod.engine = orig_engine


@pytest.fixture()
def client(db_session: Session) -> Generator[TestClient, None, None]:
    app = create_app()

    def _override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as tc:
        yield tc
    app.dependency_overrides.clear()


def register_user(
    client: TestClient,
    *,
    email: str,
    full_name: str,
    password: str = "StrongPass!123",
    role: str = "student",
    campus: str = "Main Campus",
    db_session: Session | None = None,
) -> dict:
    resp = client.post(
        "/auth/register",
        json={
            "email": email,
            "full_name": full_name,
            "password": password,
            "campus": campus,
        },
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    if role != "student" and db_session is not None:
        user_obj = db_session.get(User, data["user_id"])
        assert user_obj is not None
        user_obj.role = role
        db_session.commit()
        data["role"] = role
        data["access_token"] = create_access_token(user_obj.id, role)
    return data


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}
