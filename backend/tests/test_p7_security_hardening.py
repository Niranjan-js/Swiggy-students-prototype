"""Phase 7 tests: production security headers, body size cap, and demo-endpoint lockdown."""

from __future__ import annotations

import pytest

from backend.app.config import get_settings


@pytest.mark.integration
def test_security_headers_and_body_size_cap(client):
    health = client.get("/health")
    assert health.status_code == 200
    assert health.headers.get("x-content-type-options") == "nosniff"
    assert health.headers.get("x-frame-options") == "DENY"
    assert "default-src 'self'" in (health.headers.get("content-security-policy") or "")
    home = client.get("/")
    assert home.status_code == 200
    assert "no-store" in (home.headers.get("cache-control") or "")

    # Request claiming Content-Length > 1 MiB must be rejected with 413
    oversized = client.post(
        "/demo/switch-persona",
        content=b"{}",
        headers={"Content-Type": "application/json", "Content-Length": str(2 * 1024 * 1024)},
    )
    assert oversized.status_code == 413


@pytest.mark.integration
def test_demo_endpoints_blocked_in_production(client, monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("JWT_SECRET_KEY", "x_very_strong_random_production_secret_key_over_64_chars_long_123456")
    get_settings.cache_clear()
    try:
        assert client.post("/demo/bootstrap").status_code == 403
        assert client.post("/demo/reset").status_code == 403
        assert client.get("/demo/personas").status_code == 403
        assert client.post("/demo/switch-persona", json={"email": "arun@campus.edu"}).status_code == 403
    finally:
        monkeypatch.delenv("ENVIRONMENT", raising=False)
        monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
        get_settings.cache_clear()


@pytest.mark.integration
def test_vercel_ephemeral_token_rehydration_and_deactivated_block(client, db_session, monkeypatch):
    import backend.app.security.auth as auth_mod
    from backend.app.database.demo_seed import deterministic_demo_user_id
    from backend.app.models.entities import User

    # 1. Demo bootstrap produces deterministic cross-instance user ID for Arun
    boot = client.post("/demo/bootstrap")
    assert boot.status_code == 200
    assert boot.json()["user_id"] == deterministic_demo_user_id("arun@campus.edu")

    # 2. Register a custom student account, then simulate hitting a fresh serverless instance
    reg = client.post(
        "/auth/register",
        json={
            "email": "niranniranjan66@gmail.com",
            "full_name": "Niran Student",
            "password": "StrongPass!2026",
            "campus": "IIT North Campus",
        },
    )
    assert reg.status_code == 201
    token = reg.json()["access_token"]
    created_uid = reg.json()["user_id"]

    # Wipe the user + cascaded profile locally as if another serverless /tmp SQLite instance handled /users/me
    user_obj = db_session.get(User, created_uid)
    assert user_obj is not None
    db_session.delete(user_obj)
    db_session.commit()

    # Without Vercel ephemeral SQLite mode, missing user fails 401
    assert client.get("/users/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401

    # With Vercel ephemeral SQLite enabled, signed non-revoked JWT recovers identity cleanly
    monkeypatch.setattr(auth_mod, "_is_vercel_ephemeral_sqlite", lambda: True)
    me = client.get("/users/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200, me.text
    assert me.json()["email"] == "niranniranjan66@gmail.com"
    assert me.json()["full_name"] == "Niran Student"

    # Deactivated account MUST remain blocked even when ephemeral rehydration is enabled
    recovered_user = db_session.get(User, created_uid)
    assert recovered_user is not None
    recovered_user.is_active = False
    db_session.commit()
    assert client.get("/users/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401
