# Phase 0 Baseline Verification Report (`BASELINE.md`)

## Environment Audit
- **OS**: Windows (PowerShell 5.1)
- **Python**: 3.12.10 (`ruff`, `pytest`, `fastapi`, `uvicorn`, `websockets`, `redis`, `psycopg`, `scikit-learn`)
- **Node.js / npm**: v22.14.0 / 10.9.2 (`scripts/e2e` using `playwright-core` + local Microsoft Edge Chromium)
- **Git CLI**: Not installed on host (`git init` / `commit` / `tag` documented as open host action)
- **Docker Desktop**: CLI present (`29.10.1`), daemon `npipe:////./pipe/dockerDesktopLinuxEngine` offline/not started in this shell session

## Defects Identified & Fixed in P0
1. **Production JWT Secret Guard Bypassed by Local `.env`**: `Settings(app_env="production")` accepted `local-dev-*` strings because `.env` loaded into `os.environ` before dataclass defaults. Tightened `_INSECURE_SECRET_MARKERS` in `backend/app/config.py`.
2. **PostgreSQL SQLite-isms in Schema & Seed**:
   - Upgraded list/dict JSON columns to `JSON().with_variant(JSONB(), "postgresql")`.
   - Fixed case-sensitive email duplicate loophole in `/auth/register` and `/auth/login` plus added `ix_users_email_lower`.
   - Added explicit `db.flush()` after `FoodItem` inserts before `FoodNutrition` children in `seed.py`.
   - Added `ensure_utc()` for naive SQLite vs tz-aware Postgres datetimes.
3. **Frontend / E2E Real User Bugs Found & Fixed**:
   - `frontend/js/app.js` read `swiggyRes.menu_items` instead of `swiggyRes.menu_results` returned by `/swiggy/search`, causing empty restaurant & dish dropdowns in Group Ordering (`POST /group-orders -> 422`).
   - `frontend/js/app.js` double-escaped HTML entities from server-sanitized chat messages (`let's` -> `let&#x27;s`) and lacked auto-scroll to newest chat messages in `#circle-chat-box`.
   - Tab navigation (`group`, `circles`, `rewards`) now refreshes dynamic server state on click so newly registered/ready circle peers appear immediately.
   - Added `/favicon.ico` route and removed render-blocking external Google Fonts `<link>` so sandboxed webviews render immediately with zero 404s.

## Baseline Command Results (Observed)
- `ruff check backend ml`: **0 errors** (`All checks passed!`)
- `python -m pytest --durations=5 -q`: **20 passed in 42.20s** (down from 146s for 13 tests)
- `scripts/smoke.ps1 -BaseUrl http://127.0.0.1:8019`: **PASSED** (`/health`, `/docs`, `/`, `/static/css/stitch.css`, `/auth/register`, `/auth/login`)
- `node scripts/e2e/golden_path.mjs`: **PASSED WITH 0 ERRORS & 6 SCREENSHOTS** in `docs/screens/`:
  - `01_dashboard_desktop.png` (1280x800 Dashboard, zero horizontal overflow)
  - `02_nutrition_excluded.png` (Peanut allergy exclusion verification)
  - `03_circles_ws_chat_user_b.png` (2-context live WebSocket chat + poll vote + duplicate 409 check)
  - `04_group_order_celebration.png` (2-user Group Order ready/confirm + confetti Celebration Modal + Reward ledger)
  - `05_campusfest.png` (Spectrum Cultural Fest + Demand Forecast controls)
  - `06_mobile_dashboard.png` (390x844 mobile layout, zero overflow)
