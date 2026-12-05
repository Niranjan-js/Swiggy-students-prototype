"""Environment-driven application configuration with production safety checks."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
load_dotenv(ROOT_DIR / ".env")

DEFAULT_DEV_JWT_SECRET = "dev-only-ephemeral-secret-change-in-production-min-32b"
_INSECURE_SECRET_MARKERS = ("dev-only", "local-dev", "change-this", "change-me", "placeholder")


def _default_database_url() -> str:
    if os.getenv("DATABASE_URL"):
        return os.environ["DATABASE_URL"]
    if os.getenv("VERCEL") == "1":
        return "sqlite:////tmp/nutricircle.db"
    return f"sqlite:///{(ROOT_DIR / 'nutricircle.db').as_posix()}"


def _default_cors_origins() -> tuple[str, ...]:
    base = [
        o.strip()
        for o in os.getenv(
            "CORS_ORIGINS",
            "http://localhost:3000,http://localhost:5173,http://127.0.0.1:8000,http://localhost:8000",
        ).split(",")
        if o.strip()
    ]
    for env_host in (os.getenv("VERCEL_URL"), os.getenv("VERCEL_PROJECT_PRODUCTION_URL")):
        if env_host:
            origin = env_host if env_host.startswith("http") else f"https://{env_host}"
            if origin not in base:
                base.append(origin)
    return tuple(base)


@dataclass(frozen=True)
class Settings:
    app_name: str = field(default_factory=lambda: os.getenv("APP_NAME", "Swiggy NutriCircle AI"))
    app_env: str = field(default_factory=lambda: os.getenv("ENVIRONMENT", os.getenv("APP_ENV", "development")))
    debug: bool = field(default_factory=lambda: os.getenv("DEBUG", "false").lower() == "true")
    log_level: str = field(default_factory=lambda: os.getenv("LOG_LEVEL", "INFO"))

    database_url: str = field(default_factory=_default_database_url)
    test_database_url: str = field(default_factory=lambda: os.getenv("TEST_DATABASE_URL", ""))
    redis_url: str = field(default_factory=lambda: os.getenv("REDIS_URL", "redis://localhost:6379/0"))

    jwt_secret_key: str = field(default_factory=lambda: os.getenv("JWT_SECRET_KEY", DEFAULT_DEV_JWT_SECRET))
    jwt_algorithm: str = field(default_factory=lambda: os.getenv("JWT_ALGORITHM", "HS256"))
    jwt_expire_minutes: int = field(default_factory=lambda: int(os.getenv("JWT_ACCESS_TOKEN_EXPIRE_MINUTES", "120")))

    gemini_api_key: str = field(default_factory=lambda: os.getenv("GEMINI_API_KEY", ""))
    gemini_model: str = field(default_factory=lambda: os.getenv("GEMINI_MODEL", "gemini-2.5-flash"))
    gemini_timeout_s: float = field(default_factory=lambda: float(os.getenv("GEMINI_TIMEOUT_S", "8")))
    gemini_max_retries: int = field(default_factory=lambda: int(os.getenv("GEMINI_MAX_RETRIES", "2")))
    ai_mode: str = field(default_factory=lambda: os.getenv("AI_MODE", "auto"))
    ai_daily_quota_per_user: int = field(default_factory=lambda: int(os.getenv("AI_DAILY_QUOTA_PER_USER", "50")))

    swiggy_mcp_mode: str = field(default_factory=lambda: os.getenv("SWIGGY_MCP_MODE", "sandbox_fallback"))
    swiggy_mcp_endpoint: str = field(default_factory=lambda: os.getenv("SWIGGY_MCP_ENDPOINT", ""))
    swiggy_mcp_access_token: str = field(default_factory=lambda: os.getenv("SWIGGY_MCP_ACCESS_TOKEN", ""))

    bootstrap_admin_email: str = field(default_factory=lambda: os.getenv("BOOTSTRAP_ADMIN_EMAIL", ""))
    bootstrap_admin_password: str = field(default_factory=lambda: os.getenv("BOOTSTRAP_ADMIN_PASSWORD", ""))

    cors_origins: tuple[str, ...] = field(default_factory=_default_cors_origins)
    prompts_dir: Path = ROOT_DIR / "prompts"

    @property
    def environment(self) -> str:
        return self.app_env

    def validate_runtime_security(self) -> None:
        """Fail fast in production if insecure/placeholder JWT secrets are active."""
        if self.app_env.lower() == "production":
            lowered = (self.jwt_secret_key or "").lower()
            if (
                not self.jwt_secret_key
                or self.jwt_secret_key == DEFAULT_DEV_JWT_SECRET
                or any(marker in lowered for marker in _INSECURE_SECRET_MARKERS)
                or len(self.jwt_secret_key) < 32
            ):
                raise RuntimeError(
                    "SECURITY BLOCK: JWT_SECRET_KEY must be set to a unique >=32 character secret in production."
                )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
