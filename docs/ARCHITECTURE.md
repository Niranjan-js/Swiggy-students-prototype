# Architecture Overview — Swiggy NutriCircle AI

Swiggy NutriCircle AI is a **safety-first, hybrid AI campus food & social-commerce ecosystem** uniting deterministic dietary/allergen enforcement, scikit-learn ML pipelines, guarded structured LLM intelligence, WebSocket/Redis group collaboration, and Swiggy MCP checkout boundaries.

---

## 1. High-Level System Architecture

```mermaid
flowchart TB
    UI["React 18 + TypeScript + Tailwind PWA<br/>(frontend_react/dist • Stitch Palette)"]
    API["FastAPI Backend + Security Middleware<br/>(1 MiB Body Cap • CSP/XSS Headers • JWT + Argon2id)"]
    WS["CircleConnectionManager<br/>(WebSockets + Redis Pub/Sub Fan-out)"]
    DB[("PostgreSQL 16 (Prod/Docker)<br/>or SQLite (Local Dev)<br/>JSONB Variant Columns")]
    REDIS[("Redis 7<br/>Token Revocation • Daily AI Quota • Pub/Sub")]

    subgraph Agents["Multi-Agent Orchestration Layer (Zero LLM Paths to Payment/Verify)"]
        ORCH["NutriCircleOrchestrator<br/>(Injection Guard -> Deterministic -> Gemini Router -> Merge)"]
        NUTR["NutritionAgent<br/>(Stage-1 Hard Filter + Stage-2 TF-IDF/Macro + Feedback)"]
        MATCH["CircleMatchAgent<br/>(PublicMatchProfile Only • Campus Isolation + KMeans)"]
        GROUP["GroupOrderAgent<br/>(Zero-Drift Split • Explicit Confirmation Gate)"]
        FEST["CampusFestAgent<br/>(Proposed-Only AI Extraction • OrganizerRBAC Verify)"]
        FC["DemandForecastAgent<br/>(Causal Lags • ExtraTrees • OOF Conformal 80%)"]
        REW["RewardAgent<br/>(Append-Only Idempotent Points + Campus Leaderboard)"]
    end

    LLM["StructuredLLMClient<br/>(Gemini 2.5 Flash • Schema Enforce • Retry • 60s Circuit Breaker)"]
    MCP["SwiggyMCPClient<br/>(sandbox_fallback Default / live_http Ready)"]

    UI <-->|HTTPS REST| API
    UI <-->|WSS Real-Time Chat & Polls| WS
    API --> Agents
    WS <--> REDIS
    API --> DB
    API --> REDIS
    ORCH & NUTR & FEST --> LLM
    GROUP --> MCP
```

---

## 2. Core Trust & Safety Boundaries

1. **Deterministic Safety Boundary (`NutritionAgent` & `HybridNutritionRecommender`):**
   - Stage 1 filters out unavailable dishes, diet-hierarchy mismatches (`vegan < vegetarian < eggetarian < non_vegetarian`), declared allergies + cross-contact risks + raw ingredient aliases, over-budget dishes, and unverified ingredients (when user has allergies or strict diets).
   - Stage 2 computes `S = 0.30*N + 0.25*P + 0.20*B + 0.15*T + 0.10*R + fb_delta` (with `|fb_delta| <= 0.06` from `UserMealFeedback`) plus optional Gemini natural-language summary strictly scoped to the already-filtered `safe_ids` subset. Any hallucinated IDs returned by the LLM are dropped and audited.
2. **Privacy-Preserving Social Graph (`CircleMatchAgent` & `CircleMatchEngine`):**
   - `PublicMatchProfile` exposes solely `{diet_type, budget_min, budget_max, cuisines, taste_tags, food_goals, meal_timings, campus, allow_cross_college}`.
   - Sensitive `Allergy`, restriction, and health notes NEVER enter cosine similarity, KMeans clustering, or peer directory endpoints (`/users/directory`).
3. **Human-Gated Action Boundaries:**
   - **Orders (`GroupOrderAgent`):** `POST /group-orders/{id}/confirm` requires all members ready, server recomputation of totals/discounts, and explicit HTTP `explicit_confirmation=True`. If Swiggy MCP checkout throws an error/timeout (`504`), local DB transaction rolls back cleanly so status stays `draft`.
   - **Campus Events (`CampusFestAgent`):** Poster extraction (`POST /events/extract-poster`) enforces `verification_status="proposed"`; only authenticated `organizer` or `admin` roles may transition events to `verified`.

---

## 3. Data & Real-Time Layer

- **Dual-Dialect ORM (`backend/app/models/entities.py`):** Uses `JSON().with_variant(JSONB(), "postgresql")`, lowercase functional index `ix_users_email_lower`, UTC datetime normalization (`ensure_utc`), and numbered idempotent startup migrations (`001_initial_schema`, `002_add_p3_student_features`).
- **Cross-Worker Scalability:** `CircleConnectionManager` publishes chat/poll/order events to Redis Pub/Sub channels tagged by `origin_worker_id` (gracefully falling back to local broadcast if Redis is offline). `SlidingWindowRateLimiter` & JWT JTI revocation share Redis state.
