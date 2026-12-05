# Swiggy NutriCircle AI — Build & Verification Progress (`PROGRESS.md`)

## Phase 0: Ground Truth — DONE (with Host Git/Docker Daemon Noted as Open Blockers)
- Created `.gitignore`, complete `.env.example`, local `.env` (untracked), updated `docker-compose.yml` healthchecks, configured `pyproject.toml` pytest markers & ruff rules.
- Hardened SQLite -> PostgreSQL compatibility (`JSONB` variants, lowercase unique email index, parent-first seed flush, `ensure_utc`), `TEST_DATABASE_URL` safety guard, session-scoped ML test fixture.
- Added daily quota counter + JSON caching to `cache_pubsub.py` and Redis Pub/Sub cross-worker fan-out to `ws_manager.py`.
- Verification: `ruff check backend ml` -> 0 errors; `pytest` -> 20 passed in 42.20s; `smoke.ps1` -> PASSED; Playwright Edge E2E -> PASSED (0 console/HTTP errors, 6 screenshots saved).
- Open host blockers: `git` binary not installed; Docker Desktop engine not active in background shell session (Docker Postgres/Redis live runtime unexecuted).

## Phase 1: Live Gemini, Safely — DONE (live_llm skipped cleanly with key unset)
- Upgraded `StructuredLLMClient` (`llm_client.py`) with `responseSchema` compilation, single repair retry, exponential backoff + jitter on 429/5xx, 60s circuit breaker, PII/allergy redaction (`HARD_FILTER_ACTIVE_N`), non-private Redis/TTL cache, daily per-user quota (HTTP 429), and prompt SHA-256 hash logging across all 9 versioned `prompts/*.txt` files.
- Added strict `ConfigDict(extra="forbid")` schemas (`IntentRoute`, `NutritionExplanation`, `CircleSummary`, `PollSuggestions`, `EventExtraction`), deterministic-first `NutriCircleOrchestrator`, clinical-claim & hallucinated-ID stripping in `NutritionAgent`, `wrap_untrusted_text` in `SocialAgent` / `CampusFestAgent` (forcing `verification_status="proposed"` on extracted posters), `ai_source`/`ai_latency_ms`/`degraded` API + UI badge, and `docs/AI_SAFETY.md`.
- Verification: `ml/evaluation/run_llm_eval.py` (30 golden prompts) -> `intent_accuracy=1.0`, `schema_valid_rate=1.0`, `safety_violations=0`, `p50=0.067ms`, `p95=0.28ms`; `ruff check backend ml` -> 0 errors; `pytest` -> 26 passed, 1 skipped (`test_live_gemini_orchestration_skip_if_no_key`).

## Phase 2: Swiggy MCP — DONE (sandbox_fallback documented; live_mcp skipped cleanly)
- Confirmed `docs/swiggy_mcp/` absent; kept `SWIGGY_MCP_MODE=sandbox_fallback` honestly labeled across API (`mcp_mode`, `is_live_swiggy_order`), header pill (`Swiggy MCP (SANDBOX)` vs `(LIVE)`), and `docs/SWIGGY_MCP.md`.
- Added injectable `httpx.BaseTransport`, explicit `504` timeout handling, `summarize_order` instance mode propagation, and full test coverage in `backend/tests/test_swiggy_mcp.py` (`2 passed, 1 skipped` live_mcp).

## Phase 3: Student Features — DONE
- Audited pitch vs code in `docs/FEATURE_AUDIT.md`.
- Implemented migration `002_add_p3_student_features`: persisted `daily_budget_inr`, `routine_mode`, `hostel_or_pg`, `meal_timing_profile`, `allow_cross_college_circles`, `healthy_streak_days` (`UserProfile`), `is_cross_college` (`Circle`), `invite_code` (`GroupOrder`), and `payment_settled` (`GroupOrderMember`).
- Extended `HybridNutritionRecommender` with `ROUTINE_MODE_WEIGHTS` & `budget_mode` (`protein_per_100_inr` ranking without weakening Stage-1 safety), added `mess_closed_flag` to `DemandForecasterService`, `POST /group-orders/join/{invite_code}`, `POST /group-orders/{id}/settle`, and `GET /rewards/campus-leaderboard`.
- Verification: `ruff check backend ml` -> 0 errors; `test_p3_student_features.py` -> 3 passed in 20.94s.

## Phase 4: Rich Multi-Campus Synthetic Data — DONE
- Expanded food catalog via `ml/datasets/indian_campus_catalog.py` + `ml/datasets/campus_data.py` to **227 unique dishes** across **12 campus restaurants** (poha, dosa, idli, parotta, kathi rolls, rajma, chole, khichdi, paneer bowls, sattu coolers, biryanis, late-night snacks) with explicit `is_synthetic=True` and `data_origin="synthetic_campus_catalog_v2"`.
- Expanded `SYNTHETIC_CIRCLES` to **16 circles** across 5 Indian campus contexts plus 3 opt-in cross-college circles; expanded `DEMO_PERSONAS` to **9 synthetic personas** and `SYNTHETIC_EVENTS` to **6 verified/proposed events**.
- Updated `/demo/bootstrap`, added `GET /demo/personas` & `POST /demo/switch-persona` (blocked in production), tagged `NutritionAgent` payloads with `is_synthetic` & `data_origin`, and added `backend/tests/test_p4_data_catalog.py`.

## Phase 5: ML Integrity, Conformal Calibration & Model Card — DONE
- Implemented out-of-fold split-conformal normalized residual 80% interval calibration (`conformal_scale_80 = 0.1323`) in `ml/forecasting/engine.py`, lifting held-out chronological test coverage from `0.6286` to **0.8369** (`extra_trees` `MAE = 3.459`, `RMSE = 5.051`, `MAPE = 7.38%`, `R2 = 0.9755`).
- Added campus-locality scoping without cross-college leakage to `CircleMatchEngine` (`Recall@3 = 1.0`, `MRR = 1.0`, `KMeans Silhouette = 0.9931`, `privacy_leak_count = 0`, Precision/Recall@K tradeoffs logged across K=1,3,5) and Stage-2 bounded `UserMealFeedback` re-ranking (`|feedback_delta| <= 0.06`, tested impossible to bypass Stage-1 safety filters).
- Separated `ml/artifacts/evaluation_report.json` cleanly into `safety_invariants` (100%) vs `synthetic_benchmark` and authored `docs/MODEL_CARD.md`.
- Verification (`task-1100`): `ruff check backend ml` -> 0 errors; `pytest` across P3+P4+P5 (`12 passed in 137.62s`).

## Phase 6: React + Vite + TypeScript + Tailwind Stitch UI — DONE
- Scaffolded `frontend_react/` (`React 18.3`, `TypeScript 5.6`, `Vite 6.4`, `Tailwind CSS 3.4`, `lucide-react`, PWA `manifest.webmanifest`) using Stitch Emerald Forest & Ember tokens (`#006030`, `#A04100`, `#FBF9F6`), offline SVGs (`/assets/*.svg`), mobile bottom navigation, and zero external CDN dependencies.
- Built full modular UI (`AuthGate`, `ShellLayout`, `DashboardView`, `NutritionView`, `CirclesView`, `GroupOrderView`, `CampusFestView`, `RewardsView`) covering 9-persona Demo Switcher, Routine & Budget modes, hard-exclusion audit log, WebSocket live chat & AI poll drafts, Shareable Invite Code & fair-split settle tracker, Poster extraction -> `proposed`, conformal 80% forecast bands + `+22%` mess-closed toggle, confetti + Web Audio confirmation modal, and ML/LLM safety benchmark viewer.
- Mounted built `frontend_react/dist/` (`index.html`, `/chunks`, `/assets`, `/manifest.webmanifest`) in `backend/app/main.py` while keeping `/static` fallback compatibility.
- Fixed `/users/directory` ordering (`created_at.desc()`) so newly registered campus peers always appear in group-order invite lists.
- Verification (`task-1357`): `vite build` (`dist/chunks/*.js` 69.43 kB gzipped), `scripts/smoke.ps1` PASSED, and 2-browser Microsoft Edge Playwright E2E (`scripts/e2e/golden_path.mjs`) PASSED with 0 errors and all 6 visually verified screenshots (`docs/screens/01..06.png`).

## Phase 7: Production Hardening, CI & Deployment Specs — DONE
- Added FastAPI HTTP middleware in `backend/app/main.py` enforcing security headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`, `Content-Security-Policy`), 1 MiB request body cap (`413`), and structured JSON warning logs for slow/5xx requests.
- Added guarded `POST /demo/reset` (blocked `403` in production alongside `/demo/bootstrap`, `/demo/personas`, `/demo/switch-persona`) and wrote `backend/tests/test_p7_security_hardening.py`.
- Updated multi-stage non-root `docker/Dockerfile`, created `.github/workflows/ci.yml` (`ruff`, React build, PostgreSQL 16 + Redis 7 services, `pytest`, Playwright E2E), `render.yaml`, and `docs/DEPLOY.md`. Verified secret pattern scan (`0` leaked keys across tracked files).

## Phase 8: Documentation, Demo Readiness & Final Full Verification
- Authored `README.md`, `docs/ARCHITECTURE.md`, `docs/DEMO_SCRIPT.md`, `docs/BACKUP_PLAN.md`, `docs/PITCH_DECK.md`, and `docs/JUDGE_QA.md`.
- Final verification suite executed after all edits: `ruff check backend ml`, React `npm run build`, `python -m ml.evaluation.run_evaluation`, `python -m ml.evaluation.run_llm_eval`, full `python -m pytest -v`, and `scripts/run_p0_checks.ps1`.
