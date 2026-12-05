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
