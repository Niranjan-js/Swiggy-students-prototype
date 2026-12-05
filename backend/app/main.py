"""Swiggy NutriCircle AI - FastAPI Application Entrypoint."""

from __future__ import annotations

import json
import logging
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select, text

from backend.app.api.routes_admin import router as admin_router
from backend.app.api.routes_auth_users import router as auth_users_router
from backend.app.api.routes_nutrition_circles import router as nutrition_circles_router
from backend.app.api.routes_orders_events_ml import router as orders_events_ml_router
from backend.app.config import get_settings
from backend.app.database.demo_seed import ensure_demo_seeded
from backend.app.database.migrations import run_schema_migrations
from backend.app.database.seed import seed_database
from backend.app.database.session import (
    Base,
    SessionLocal,
    engine,
    mark_runtime_initialized,
    register_runtime_init_hook,
)
from backend.app.models.entities import DietaryPreference, NutritionProfile, User, UserProfile
from backend.app.security.auth import hash_password
from backend.app.services.cache_pubsub import shared_cache_store
from backend.app.services.ws_manager import ws_manager

settings = get_settings()
logging.basicConfig(level=getattr(logging, settings.log_level.upper(), logging.INFO))
logger = logging.getLogger("nutricircle")

FRONTEND_DIR = Path(__file__).resolve().parents[2] / "frontend"
FRONTEND_DIST_DIR = Path(__file__).resolve().parents[2] / "frontend_react" / "dist"


def _bootstrap_admin_if_configured(db) -> None:
    if settings.bootstrap_admin_email and settings.bootstrap_admin_password:
        email = settings.bootstrap_admin_email.strip().lower()
        existing = db.scalar(select(User).where(User.email == email))
        if existing is None:
            admin = User(
                email=email,
                full_name="Campus Admin",
                password_hash=hash_password(settings.bootstrap_admin_password),
                role="admin",
                campus="Main Campus",
            )
            db.add(admin)
            db.flush()
            db.add(UserProfile(user_id=admin.id))
            db.add(DietaryPreference(user_id=admin.id, diet_type="vegetarian", restrictions=[]))
            db.add(NutritionProfile(user_id=admin.id))
            db.commit()


def _run_startup_init() -> None:
    """Create tables, run idempotent migrations, seed catalog, and ensure Vercel demo state."""
    settings.validate_runtime_security()
    Base.metadata.create_all(bind=engine)
    applied_migrations = run_schema_migrations(engine)
    fast_startup = os.getenv("NUTRICIRCLE_FAST_STARTUP", "0") == "1" or os.getenv("VERCEL") == "1"
    db = SessionLocal()
    try:
        seed_info = seed_database(db, include_demand_history=not fast_startup)
        if os.getenv("VERCEL") == "1" and settings.app_env.lower() != "production" and "PYTEST_CURRENT_TEST" not in os.environ:
            ensure_demo_seeded(db)
        _bootstrap_admin_if_configured(db)
        mark_runtime_initialized()
        logger.info("Startup complete | migrations=%s | seed=%s", applied_migrations, seed_info)
    finally:
        db.close()


register_runtime_init_hook(_run_startup_init)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    _run_startup_init()
    await ws_manager.start()
    try:
        yield
    finally:
        await ws_manager.stop()


_NO_CACHE_HTML_HEADERS = {
    "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
    "Pragma": "no-cache",
    "CDN-Cache-Control": "no-store",
    "Vercel-CDN-Cache-Control": "no-store",
}


def create_app() -> FastAPI:
    app = FastAPI(
        title="Swiggy NutriCircle AI API",
        description="Campus Food Discovery, Nutrition AI, Circle Matching, Group Ordering, CampusFest, Rewards & Demand Forecasting.",
        version="1.2.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )

    max_body_bytes = 1_048_576

    @app.middleware("http")
    async def security_headers_and_limits(request: Request, call_next):
        content_length = request.headers.get("content-length")
        if content_length:
            try:
                if int(content_length) > max_body_bytes:
                    return JSONResponse(status_code=413, content={"detail": "Request body exceeds 1 MiB limit"})
            except ValueError:
                return JSONResponse(status_code=400, content={"detail": "Invalid Content-Length header"})

        t0 = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        if not request.url.path.startswith(("/docs", "/redoc", "/openapi.json")):
            response.headers.setdefault(
                "Content-Security-Policy",
                "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                "img-src 'self' data:; connect-src 'self' ws: wss:; frame-ancestors 'none'",
            )
        if response.status_code >= 500 or elapsed_ms > 2000.0:
            logger.warning(
                json.dumps(
                    {
                        "event": "http_request",
                        "method": request.method,
                        "path": request.url.path,
                        "status": response.status_code,
                        "latency_ms": elapsed_ms,
                    }
                )
            )
        return response

    app.include_router(auth_users_router)
    app.include_router(nutrition_circles_router)
    app.include_router(orders_events_ml_router)
    app.include_router(admin_router)

    @app.get("/health", tags=["system"])
    def health_check():
        db_ok = True
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
        except Exception:
            db_ok = False
        return {
            "status": "ok" if db_ok else "degraded",
            "service": settings.app_name,
            "environment": settings.app_env,
            "ai_mode": settings.ai_mode,
            "gemini_configured": bool(settings.gemini_api_key.strip()),
            "swiggy_mcp_mode": settings.swiggy_mcp_mode,
            "cache_backend": shared_cache_store.backend_name,
            "ws_pubsub_backend": ws_manager.pubsub_backend,
            "database_ok": db_ok,
        }

    if FRONTEND_DIST_DIR.exists() and (FRONTEND_DIST_DIR / "index.html").exists():
        if (FRONTEND_DIST_DIR / "chunks").exists():
            app.mount("/chunks", StaticFiles(directory=str(FRONTEND_DIST_DIR / "chunks")), name="react-chunks")
        if (FRONTEND_DIST_DIR / "assets").exists():
            app.mount("/assets", StaticFiles(directory=str(FRONTEND_DIST_DIR / "assets")), name="react-assets")
        if FRONTEND_DIR.exists():
            app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static-legacy")

        @app.get("/", include_in_schema=False)
        def serve_frontend():
            return FileResponse(str(FRONTEND_DIST_DIR / "index.html"), headers=_NO_CACHE_HTML_HEADERS)

        @app.get("/manifest.webmanifest", include_in_schema=False)
        def serve_manifest():
            return FileResponse(str(FRONTEND_DIST_DIR / "manifest.webmanifest"), media_type="application/manifest+json")

        @app.get("/favicon.ico", include_in_schema=False)
        def serve_favicon():
            return FileResponse(str(FRONTEND_DIST_DIR / "assets" / "avatar-arun.svg"), media_type="image/svg+xml")
    elif FRONTEND_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")

        @app.get("/", include_in_schema=False)
        def serve_frontend():
            return FileResponse(str(FRONTEND_DIR / "index.html"), headers=_NO_CACHE_HTML_HEADERS)

        @app.get("/favicon.ico", include_in_schema=False)
        def serve_favicon():
            return FileResponse(str(FRONTEND_DIR / "assets" / "avatar-arun.svg"), media_type="image/svg+xml")

    return app


app = create_app()
