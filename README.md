# Swiggy NutriCircle AI — Campus Food & Social Commerce Ecosystem

**Swiggy NutriCircle AI** transforms campus food ordering from a solitary search into a nutrition-safe, privacy-preserving social ecosystem uniting **Nutrition AI**, **Circle Match AI**, **Real-Time Group Ordering**, **CampusFest AI**, **Split-Conformal Demand Forecasting**, and **Reward AI**.

> **Honesty & Safety Notice:** Dietary, allergen, cross-contact, budget, and human-confirmation rules are **100% deterministic code invariants** enforced before any ML model or LLM executes. All menu/demand datasets in this repository are explicitly labeled **synthetic** (`synthetic_campus_catalog_v2`, `synthetic_campus_demand_v1`), and Swiggy integration runs in explicit `sandbox_fallback` mode unless live MCP credentials are configured.

---

## System Architecture

```mermaid
flowchart TB
    UI["React 18 + TypeScript + Tailwind PWA (frontend_react/dist)"]
    API["FastAPI + Security Middleware (1 MiB Cap • CSP/XSS Headers • JWT Argon2id)"]
    WS["CircleConnectionManager (WebSockets + Redis Pub/Sub Fan-out)"]
    DB[("PostgreSQL 16 (Prod/Docker) / SQLite (Local Dev)")]
    REDIS[("Redis 7 (Revocation • Daily AI Quota • Pub/Sub)")]

    subgraph Agents["Multi-Agent Layer (Zero LLM Paths to Payment or Verification)"]
        ORCH["NutriCircleOrchestrator"]
        NUTR["NutritionAgent (Stage-1 Hard Filter + Stage-2 TF-IDF/Macro)"]
        MATCH["CircleMatchAgent (PublicMatchProfile Only • Campus Isolation + KMeans)"]
        GROUP["GroupOrderAgent (Zero-Drift Split • Explicit Confirmation Gate)"]
        FEST["CampusFestAgent (Proposed-Only Extraction • Organizer Verify)"]
        FC["DemandForecastAgent (ExtraTrees + OOF Conformal 80% Intervals)"]
        REW["RewardAgent (Append-Only Idempotent Points + Campus Leaderboard)"]
    end

    LLM["StructuredLLMClient (Gemini 2.5 Flash • 60s Circuit Breaker • Fallback)"]
    MCP["SwiggyMCPClient (sandbox_fallback Default / live_http Ready)"]

    UI <-->|REST| API
    UI <-->|WebSocket| WS
    API --> Agents
    WS <--> REDIS
    API --> DB
    API --> REDIS
    ORCH & NUTR & FEST --> LLM
    GROUP --> MCP
```

---

## Key Features Implemented

1. **Nutrition AI (`ml/recommendation/engine.py`, `backend/app/agents/nutrition_agent.py`)**
   - **Stage 1 Deterministic Safety (`100%`):** Enforces availability, diet hierarchy (`vegan < vegetarian < eggetarian < non_vegetarian`), declared allergies + cross-contact risk + raw ingredient aliases, budget cap, and unknown-ingredient protection.
   - **Stage 2 Hybrid ML + Bounded Feedback:** `S = 0.30*N + 0.25*P + 0.20*B + 0.15*T + 0.10*R + fb_delta` using `TfidfVectorizer`, **Routine Modes** (`standard`, `exam_week`, `gym_day`, `late_night`, `mess_closed`), **Budget Mode** (`protein_per_100_inr`), Side-by-Side Comparison, Daily Meal Plan, and `UserMealFeedback` (`|fb_delta| <= 0.06`, never bypassing Stage 1).
2. **Circle Match AI (`ml/matching/engine.py`, `backend/app/agents/matching_agent.py`)**
   - Privacy-preserving compatibility across **16 multi-campus & opt-in cross-college circles** (`PublicMatchProfile` excludes allergies and medical data — `0` privacy leaks) + `KMeans` personas + live WebSocket chat, atomic polls (`409` duplicate-vote guard), AI summaries, and draft poll suggestions.
3. **Group Order AI (`backend/app/agents/group_order_agent.py`)**
   - Shared carts across campus kitchens (`227` dishes across `12` kitchens), shareable 8-char invite codes + WhatsApp link, server-computed zero-drift split with `CAMPUSGROUP10` (10% off at ₹500+), member Ready + Settle-Up tracking, explicit `explicit_confirmation=True` human gate, MCP rollback protection, and confetti + Web Audio confirmation modal.
4. **CampusFest AI & Conformal Demand Forecasting (`ml/forecasting/engine.py`)**
   - Verified vs student-`proposed` fest events (`POST /events/extract-poster` always lands `proposed`; only `organizer`/`admin` can verify).
   - `ExtraTrees` forecaster trained on shifted causal lags (`lag_1`, `lag_7`, rolling 7-day stats), weather/exam/fest flags, and explicit `+22%` hostel mess-closed multiplier with **out-of-fold split-conformal 80% prediction bands**.
5. **Reward AI (`backend/app/agents/reward_agent.py`)**
   - Append-only idempotent points ledger, healthy streak counter, contributor leaderboard, and Inter-Campus Challenge Leaderboard.

---

## Real vs Sandbox vs Synthetic Matrix

| Capability | Current Status | Explicit Boundary / Guardrail |
| --- | --- | --- |
| Dietary, Allergen, Cross-Contact, Budget & Confirm Checks | **REAL** (Deterministic Python + SQL constraints) | Zero LLM bypasses; `explicit_confirmation=True` strictly enforced. |
| Auth, RBAC, Security Middleware & Group Split Arithmetic | **REAL** (Argon2id + JWT JTI revocation + 1 MiB body limit + CSP) | Production mode locks down `/demo/*` (`403`) & rejects weak secrets. |
| WebSocket Circle Chat & Polls | **REAL** (FastAPI WebSockets + `redis.asyncio` Pub/Sub) | Gracefully falls back to local fan-out when Redis is offline. |
| Campus Menu (227 dishes), 16 Circles, 9 Personas, 6 Events | **SYNTHETIC** (`synthetic_campus_catalog_v2`) | Marked `is_synthetic=True` and `"Synthetic Campus Data"` UI badge. |
| Demand Forecasting History (`4,152` rows) | **SYNTHETIC** (`synthetic_campus_demand_v1`) | Explicitly documented in API `data_limitations` and [MODEL_CARD.md](file:///C:/Users/Niranjan/Downloads/swiggy%20hackathon/docs/MODEL_CARD.md). |
| Swiggy Food Search & Order Dispatch | **SANDBOX** (`SWIGGY_MCP_MODE=sandbox_fallback`) | Header shows `Swiggy MCP (SANDBOX)`; live HTTP client + `504` tests ready when credentials arrive. |
| Gemini Structured Routing / Polish | **AUTO / FALLBACK** (`AI_MODE=auto`) | Deterministic schema fallback when `GEMINI_API_KEY` is unset or rate-limited (`429`). |

---

## Measured Safety & Synthetic Benchmark Summary

- **Safety Invariants (Deterministic):** `allergen_safety_rate = 1.0`, `diet_compliance_rate = 1.0`, `budget_compliance_rate = 1.0`, `unknown_ingredient_protection_rate = 1.0`, `circle_privacy_leak_count = 0`.
- **Nutrition Recommender (Synthetic 227-item catalog, 60 profiles):** `NDCG@5 = 0.9465`, `Precision@5 = 0.7533` (vs unfiltered popularity baseline `NDCG@5 = 0.1669`, `allergen_safety_rate = 0.7467`).
- **Circle Match Engine (16 circles, 60 profiles):** `Recall@3 = 1.0`, `MRR = 1.0`, `Precision@3 = 0.6111`, `KMeans Silhouette = 0.9931`, `privacy_leak_count = 0`.
- **Demand Forecaster (3,312 train / 840 chronological test rows):** `ExtraTrees` `MAE = 3.459`, `RMSE = 5.051`, `MAPE = 7.38%`, `R2 = 0.9755`, **83.69% empirical 80% conformal interval coverage** (`conformal_scale_80 = 0.1323`).
- **LLM Guardrails (`run_llm_eval.py`, 30 prompts):** `intent_accuracy = 1.0`, `schema_valid_rate = 1.0`, `safety_violations = 0`, `p50 = 0.067 ms`, `p95 = 0.28 ms`.

---

## Screenshots (React 18 + Stitch Theme — Headless Edge Verified)

- Desktop Dashboard (`01_dashboard_desktop.png`): [docs/screens/01_dashboard_desktop.png](file:///C:/Users/Niranjan/Downloads/swiggy%20hackathon/docs/screens/01_dashboard_desktop.png)
- Nutrition AI Hard Peanut Filter (`02_nutrition_excluded.png`): [docs/screens/02_nutrition_excluded.png](file:///C:/Users/Niranjan/Downloads/swiggy%20hackathon/docs/screens/02_nutrition_excluded.png)
- Circles Multi-User WebSocket Room (`03_circles_ws_chat_user_b.png`): [docs/screens/03_circles_ws_chat_user_b.png](file:///C:/Users/Niranjan/Downloads/swiggy%20hackathon/docs/screens/03_circles_ws_chat_user_b.png)
- Group Order Confirmation & Confetti (`04_group_order_celebration.png`): [docs/screens/04_group_order_celebration.png](file:///C:/Users/Niranjan/Downloads/swiggy%20hackathon/docs/screens/04_group_order_celebration.png)
- CampusFest Multi-Campus Discovery (`05_campusfest.png`): [docs/screens/05_campusfest.png](file:///C:/Users/Niranjan/Downloads/swiggy%20hackathon/docs/screens/05_campusfest.png)
- Mobile Responsive Layout (`06_mobile_dashboard.png`): [docs/screens/06_mobile_dashboard.png](file:///C:/Users/Niranjan/Downloads/swiggy%20hackathon/docs/screens/06_mobile_dashboard.png)

---

## Quickstart (Windows PowerShell & Docker)

### Option A — Local Python + React Prebuilt Server (SQLite Dev)
```powershell
Copy-Item .env.example .env
pip install -r backend/requirements.txt
# Optional: rebuild React bundle
Push-Location frontend_react; npm install --no-audit --no-fund; npm run build; Pop-Location
# Generate ML model & evaluation reports
$env:OPENBLAS_NUM_THREADS="1"; $env:OMP_NUM_THREADS="1"
python -m ml.evaluation.run_evaluation
python -m ml.evaluation.run_llm_eval
# Start app on http://127.0.0.1:8000
uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

### Option B — Full Docker Compose Stack (PostgreSQL 16 + Redis 7 + App)
```powershell
docker compose up -d --build
```

### Environment Variables Reference (`.env.example`)
See [`.env.example`](file:///C:/Users/Niranjan/Downloads/swiggy%20hackathon/.env.example) and [`docs/DEPLOY.md`](file:///C:/Users/Niranjan/Downloads/swiggy%20hackathon/docs/DEPLOY.md) for `DATABASE_URL`, `TEST_DATABASE_URL`, `REDIS_URL`, `JWT_SECRET_KEY`, `ENVIRONMENT`, `GEMINI_API_KEY`, `GEMINI_MODEL`, `AI_MODE`, `SWIGGY_MCP_MODE`, `SWIGGY_MCP_ENDPOINT`, and `CORS_ORIGINS`.

---

## Documentation Index

- Architecture & Data Boundaries: [docs/ARCHITECTURE.md](file:///C:/Users/Niranjan/Downloads/swiggy%20hackathon/docs/ARCHITECTURE.md)
- ML Model Card & Benchmarks: [docs/MODEL_CARD.md](file:///C:/Users/Niranjan/Downloads/swiggy%20hackathon/docs/MODEL_CARD.md)
- AI Guardrails & Prompt Injection Defense: [docs/AI_SAFETY.md](file:///C:/Users/Niranjan/Downloads/swiggy%20hackathon/docs/AI_SAFETY.md)
- Swiggy MCP Contract & Resilience: [docs/SWIGGY_MCP.md](file:///C:/Users/Niranjan/Downloads/swiggy%20hackathon/docs/SWIGGY_MCP.md)
- Deployment & Production Hardening: [docs/DEPLOY.md](file:///C:/Users/Niranjan/Downloads/swiggy%20hackathon/docs/DEPLOY.md)
- Live 5-Min Demo Script & Backup Plan: [docs/DEMO_SCRIPT.md](file:///C:/Users/Niranjan/Downloads/swiggy%20hackathon/docs/DEMO_SCRIPT.md) • [docs/BACKUP_PLAN.md](file:///C:/Users/Niranjan/Downloads/swiggy%20hackathon/docs/BACKUP_PLAN.md)
- Pitch Storyboard & Judge Q&A (25+ questions): [docs/PITCH_DECK.md](file:///C:/Users/Niranjan/Downloads/swiggy%20hackathon/docs/PITCH_DECK.md) • [docs/JUDGE_QA.md](file:///C:/Users/Niranjan/Downloads/swiggy%20hackathon/docs/JUDGE_QA.md)
- Engineering Decisions & Build Progress: [docs/DECISIONS.md](file:///C:/Users/Niranjan/Downloads/swiggy%20hackathon/docs/DECISIONS.md) • [docs/PROGRESS.md](file:///C:/Users/Niranjan/Downloads/swiggy%20hackathon/docs/PROGRESS.md)
