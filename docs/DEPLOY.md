# Deployment & Production Hardening Runbook (`DEPLOY.md`)

> **Environment Scope:** Swiggy NutriCircle AI supports local SQLite development, Docker Compose PostgreSQL 16 + Redis 7 (`docker-compose.yml`), and cloud deployment via Render (`render.yaml`) + managed PostgreSQL (Neon / Supabase) + Upstash Redis. Because no cloud provider CLIs (`render`, `fly`, `railway`, `gcloud`) or active Docker engine were logged in on the build host, cloud deployment steps below are documented for operator execution.

---

## 1. Required Environment Variables (Never Commit `.env`)

| Variable | Example / Format | Required in Production? | Purpose |
| --- | --- | --- | --- |
| `ENVIRONMENT` | `production` | Yes | Disables `/demo/bootstrap`, `/demo/personas`, `/demo/switch-persona`, `/demo/reset` (`403 Forbidden`), enforces strong `JWT_SECRET_KEY`. |
| `JWT_SECRET_KEY` | 64-char random secret | Yes | App refuses startup (`RuntimeError`) if weak/dev/short secret is used in production. |
| `DATABASE_URL` | `postgresql+psycopg://user:pass@host/db?sslmode=require` | Yes | SQLAlchemy PostgreSQL 16 connection string. |
| `REDIS_URL` | `rediss://default:pass@upstash-host:6379` | Recommended | Cross-worker WebSocket pub/sub (`ws_manager`), token revocation TTLs, daily AI quota tracking. |
| `GEMINI_API_KEY` | Google AI Studio key | Optional | Enables live `gemini-2.5-flash` structured JSON extraction/routing (`AI_MODE=auto`); safely falls back to deterministic logic if unset or rate-limited. |
| `AI_MODE` | `auto` or `fallback` | Yes | Controls LLM circuit-breaker / deterministic fallback mode. |
| `SWIGGY_MCP_MODE` | `sandbox_fallback` (default) or `live_http` | Yes | Never fabricate live Swiggy orders; defaults transparently to sandbox unless official Swiggy MCP credentials are supplied. |
| `SWIGGY_MCP_ENDPOINT` | Official MCP endpoint URL | Only if `live_http` | Remote Swiggy MCP HTTP endpoint. |
| `CORS_ORIGINS` | `["https://your-app.onrender.com"]` | Yes | Explicit allowed origin list for browser CORS. |

Generate a strong secret on Windows PowerShell or Linux:
```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

---

## 2. One-Command Local Full Stack (PostgreSQL + Redis + React + FastAPI)

1. Copy `.env.example` to `.env` and fill `JWT_SECRET_KEY` (and optional `GEMINI_API_KEY`).
2. Start Docker Desktop, then launch dependencies & app:
   ```bash
   docker compose up -d --build
   ```
3. Verify healthchecks:
   ```bash
   curl http://127.0.0.1:8000/health
   ```
   Confirm `"status": "ok"`, `"database_ok": true`, `"cache_backend": "redis"`, and `"ws_pubsub_backend": "redis_pubsub"`.

---

## 3. Cloud Deployment (Render + Neon/Supabase + Upstash)

1. **Database (Neon or Supabase PostgreSQL):**
   - Create a PostgreSQL 16 project, copy the pooled connection URI, and change scheme prefix from `postgres://` or `postgresql://` to **`postgresql+psycopg://`** with `?sslmode=require`.
2. **Cache & Pub/Sub (Upstash Redis):**
   - Create a Redis instance and copy the `rediss://` connection string into `REDIS_URL`.
3. **Web Service (Render via `render.yaml`):**
   - Connect repository -> Render automatically picks up `render.yaml` + multi-stage `docker/Dockerfile` (which builds `frontend_react/dist`, generates ML artifacts, runs as non-root `appuser`, and polls `/health`).
   - Fill secrets in Render dashboard: `DATABASE_URL`, `REDIS_URL`, optional `GEMINI_API_KEY`, and update `CORS_ORIGINS` to match your custom Render domain.
   - Verify after deploy:
     - `GET /health` returns `200 OK`
     - `POST /demo/bootstrap` returns `403 Forbidden` (confirming `ENVIRONMENT=production` lockdown).

---

## 4. Built-In Production Security Controls

- **Middleware Security Headers:** `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy: camera=(), microphone=(), geolocation=()`, and strict Content-Security-Policy (`default-src 'self'`).
- **Request Body Size Cap:** Rejects HTTP requests declaring `Content-Length > 1,048,576` bytes (`1 MiB`) with `413 Payload Too Large` to prevent oversized payload abuse.
- **Auth & RBAC:** Argon2id password hashing, JWT `sub`/`role`/`jti`/`exp` enforcement, Redis + DB JTI revocation on logout/delete, sliding-window rate limits on auth and AI endpoints.
- **AI Guardrails:** Untrusted text delimiter wrapping, multilingual prompt injection filtering, strict Pydantic `extra="forbid"` output schemas, Stage-1 deterministic allergen/diet/budget filtering, and zero LLM tool paths to order confirmation or event verification.
