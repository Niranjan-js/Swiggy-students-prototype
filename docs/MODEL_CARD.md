# Model Card — Swiggy NutriCircle AI

> **Strict Separation Guarantee:** Safety invariants in Section 1 are deterministic code guarantees and never rely on statistical models or LLMs. Quantitative metrics in Section 2 are measured exclusively on explicitly labeled **synthetic** benchmark datasets (`synthetic_campus_catalog_v2` and `synthetic_campus_demand_v1`) and must not be mistaken for live Swiggy production outcomes.

---

## 1. Deterministic Safety & Privacy Invariants (100% Enforced)

| Domain | Invariant | Observed Verification Rate | Failure Mode if Bypassed |
| --- | --- | --- | --- |
| Nutrition Recommender | Allergen, cross-contact & ingredient-alias scan exclusion | **100%** (`1.0`) | Severe allergic reaction |
| Nutrition Recommender | Diet hierarchy compliance (`vegan < vegetarian < eggetarian < non_vegetarian`) | **100%** (`1.0`) | Cultural/religious/diet violation |
| Nutrition Recommender | Hard budget ceiling (`price_inr <= budget_inr`) | **100%** (`1.0`) | Affordability breach |
| Nutrition Recommender | Unknown ingredient blocking for allergen-sensitive / strict diet users | **100%** (`1.0`) | Unverified allergen exposure |
| Circle Match AI | Zero allergies, intolerances, or medical notes in `PublicMatchProfile` features | **0 leaks** (`privacy_leak_count = 0`) | Private health data exposure |
| Group Order AI | Explicit human `explicit_confirmation=True` before MCP checkout | **Enforced in API route & agent** | Unwanted financial charges |

---

## 2. Models & Quantitative Synthetic Benchmarks (`ml/artifacts/evaluation_report.json`)

### A. Hybrid Nutrition Recommender (`ml/recommendation/engine.py`)
- **Architecture:** Two-stage deterministic filter + Stage-2 weighted scoring (`S = 0.30*N + 0.25*P + 0.20*B + 0.15*T + 0.10*R + fb_delta`) using scikit-learn `TfidfVectorizer(ngram_range=(1,2))` and cosine similarity, plus routine-mode weight shifts (`standard`, `exam_week`, `gym_day`, `late_night`, `mess_closed`) and bounded Stage-2 `UserMealFeedback` re-ranking (`|fb_delta| <= 0.06`).
- **Catalog:** `227` synthetic Indian student dishes across `12` campus kitchens (`data_origin="synthetic_campus_catalog_v2"`).
- **Benchmark (`60` diverse student profiles):**
  - **NutriCircle Hybrid Recommender:** `Precision@5 = 0.7533`, `Recall@5 = 0.3767`, `NDCG@5 = 0.9465`, all 4 safety/compliance rates = `1.0`.
  - **Unfiltered Popularity Baseline:** `Precision@5 = 0.05`, `Recall@5 = 0.025`, `NDCG@5 = 0.1669`, `allergen_safety_rate = 0.7467` (unsafe 25.3% of the time).

### B. Privacy-Preserving Circle Match Engine (`ml/matching/engine.py`)
- **Architecture:** Weighted public compatibility (`M = 0.30*D + 0.25*T + 0.20*B + 0.15*C + 0.10*F`), campus-local scoping unless `allow_cross_college=True`, and unsupervised `KMeans(n_clusters=5)` persona clustering evaluated via Silhouette score.
- **Pool:** `16` circles across 5 Indian campus contexts plus 3 opt-in cross-college circles.
- **Benchmark (`60` synthetic user profiles):**
  - **At K=3:** `Precision@3 = 0.6111`, `Recall@3 = 1.0`, `MRR = 1.0`, `KMeans Silhouette = 0.9931`, `privacy_leak_count = 0`.
  - **Random Baseline:** `Precision@3 = 0.1222`, `Recall@3 = 0.1917`.
  - **Precision vs Recall Tradeoff:**
    - `top_1`: `precision = 1.0`, `recall = 0.5833`
    - `top_3`: `precision = 0.6111`, `recall = 1.0`
    - `top_5`: `precision = 0.3667`, `recall = 1.0`
  *(Precision decreases cleanly as K widens past the 1–2 ground-truth target circles per persona while recall reaches 100% by K=3.)*

### C. Campus Demand Forecaster (`ml/forecasting/engine.py`)
- **Features (Strict Causal Leakage Prevention):** `lag_1_orders`, `lag_7_orders`, `rolling_7_mean`, `rolling_7_std` computed strictly via shifted prior observations (`shift(1)`) grouped by `(category, meal_slot)`, combined with calendar (`day_of_week`, `is_weekend`, `month`, `hour`), campus signals (`event_flag`, `festival_flag`, `exam_week_flag`), weather (`rain_flag`, `temperature_c`), and poll interest (`poll_activity_score`). Note: `mess_closed_flag` applies a transparent documented `+22%` heuristic multiplier at inference time.
- **Split & Validation:** Strict chronological split (`3,312` training rows vs `840` held-out test rows) with 3 expanding chronological CV folds across RandomForest, ExtraTrees, and GradientBoosting (`n_jobs=1`).
- **Held-Out Chronological Test Metrics:**
  - `moving_average_baseline`: `MAE = 5.229`, `RMSE = 7.477`, `MAPE = 10.88%`, `R2 = 0.9462`
  - `gradient_boosting`: `MAE = 4.354`, `RMSE = 6.162`, `MAPE = 9.28%`, `R2 = 0.9635`, `CV MAE = 4.621`
  - `random_forest`: `MAE = 3.889`, `RMSE = 5.519`, `MAPE = 8.32%`, `R2 = 0.9707`, `CV MAE = 4.684`
  - **Selected Best (`extra_trees`):** `MAE = 3.459`, `RMSE = 5.051`, `MAPE = 7.38%`, `R2 = 0.9755`, `CV MAE = 3.92`
- **Interval Calibration Method:** Out-of-fold split-conformal normalized residual quantile (`conformal_scale_80 = 0.1323`) yielding **`interval_80_coverage = 0.8369` (83.7% empirical coverage on held-out test rows targeting nominal 80%)**, improving upon uncalibrated tree-variance intervals (`0.6286`).

---

## 3. Intended Use, Ethics & Known Limitations
- **Non-Clinical Boundary:** Scores and explanations are engineering weights for campus food discovery—never medical, dietetic, or diagnostic guidance. Severe allergies require user verification at the kitchen/restaurant level.
- **Synthetic Demand Data:** Forecasting metrics reflect structured synthetic time series (`synthetic_campus_demand_v1`) rather than proprietary live delivery logs; real deployment requires retraining on live restaurant/campus order streams and recalibrating `conformal_scale_80`.
- **Feedback Safeguard:** Implicit/explicit `UserMealFeedback` signals are clipped to `|feedback_delta| <= 0.06` and executed strictly after deterministic dietary/allergen/budget filtering, preventing preference drift from ever recommending unsafe meals.
