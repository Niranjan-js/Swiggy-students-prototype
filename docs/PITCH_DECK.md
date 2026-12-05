# Pitch Deck Storyboard (10 Slides) — Swiggy NutriCircle AI

---

### Slide 1 — Title
**Swiggy NutriCircle AI: Nutrition-Aware Social Commerce for Indian Campuses**
- Turning solo campus meal ordering into an allergy-safe, budget-smart, collective ordering ecosystem.

### Slide 2 — The Campus Problem
- **Allergy Anxiety:** Students with peanut, gluten, or dairy allergies risk cross-contact on generic popularity feeds (25.3% unsafe rate on naive popularity baseline in our synthetic 227-dish audit).
- **Tight Hostel Budgets:** ₹120–₹160 per-meal budgets clash with solo delivery fees unless students coordinate groups.
- **Coordination Friction:** WhatsApp poll chaos, uneven split math, unverified campus fest menus, and mess-closure demand spikes.

### Slide 3 — Our Core Thesis
> Stop asking only *"What do you want to order?"*  
> Ask: *"What fits your nutrition & budget safely, who shares your taste, and how can your hostel circle unlock better prices together?"*

### Slide 4 — Deterministic Stage-1 Safety + Hybrid ML (`Nutrition AI`)
- **Stage 1 (Zero-ML Deterministic Guardrail):** Diet hierarchy + allergen/cross-contact/ingredient-alias scan + unknown-ingredient protection + strict rupee budget ceiling (`100%` verified compliance).
- **Stage 2 (ML + Bounded Feedback):** TF-IDF similarity + macro balance + routine modes (`exam_week`, `gym_day`, `late_night`, `mess_closed`) + **Budget Mode (Protein/₹100)** + bounded Stage-2 `UserMealFeedback` calibration (`NDCG@5 = 0.9465`).

### Slide 5 — Privacy-Preserving Community Graph (`Circle Match AI`)
- Weighted multi-vector similarity (`M = 0.30*D + 0.25*T + 0.20*B + 0.15*C + 0.10*F`) + `KMeans` personas (`Silhouette = 0.9931`).
- **Privacy Guarantee:** Private allergies & dietary notes are stripped before vectorization (`0` leaks across 16 campus & opt-in cross-college circles).

### Slide 6 — Live Group Coordination & Atomic Fair Split (`Group Order AI`)
- Real-time WebSocket chat & atomic polls (`Redis Pub/Sub` multi-worker fan-out + `409` anti-double-vote constraint).
- Shareable 8-char invite code + WhatsApp link, zero-drift integer-paise/rupee fair split calculator, per-student settlement tracker, and `CAMPUSGROUP10` discount unlock at ₹500+.

### Slide 7 — Explicit Confirmation & Guarded AI Architecture
- **No autonomous purchases:** LLMs have zero call-graph access to `confirm_order` or `verify_event`.
- Gemini 2.5 Flash wrapped in `StructuredLLMClient` with `extra="forbid"` schemas, multilingual injection filtering (`0` violations across 30 golden prompts), 60s circuit breaker, and deterministic fallback.

### Slide 8 — CampusFest AI & Split-Conformal Demand Forecasting
- Verified vs `proposed` fest stall discovery (`POST /events/extract-poster` always lands unverified!).
- `ExtraTrees` forecaster trained with strict shifted causal lags (`lag_1`, `lag_7`, rolling 7-day stats), weather/exam/fest flags, and `+22%` mess-closed signal (`R2 = 0.9755`, **83.7% empirical coverage** via OOF split-conformal 80% prediction bands on held-out chronological synthetic data).

### Slide 9 — Gamified Retention (`Reward AI`) & Technical Maturity
- Append-only idempotent points ledger, healthy streak counter, and Inter-Campus Leaderboard.
- Production hardening: PostgreSQL 16 + Redis 7 Docker readiness, JWT + Argon2id JTI revocation, CSP/size-cap security middleware, automated GitHub Actions CI + Playwright Edge E2E.

### Slide 10 — Honest Transparency & Next Steps with Swiggy
- **Clear Today vs Integration Ready:** All UI & API responses explicitly distinguish **deterministic safety**, **synthetic training/benchmark data**, and **Swiggy MCP SANDBOX vs LIVE HTTP mode**.
- **Path to Live Swiggy Pilot:** Swap `SWIGGY_MCP_MODE=live_http` with Swiggy restaurant catalog & checkout credentials, retrain `ExtraTrees` + recalibrate `conformal_scale_80` on live campus order logs, and launch IIT/NIT campus ambassador cohorts.
