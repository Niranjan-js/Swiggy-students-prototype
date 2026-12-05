# Swiggy NutriCircle AI — Pitch vs Code Reality Audit (`FEATURE_AUDIT.md`)

Conducted before Phase 3 implementation to ensure honest tracking between blueprint claims and implemented functionality.

| Feature Domain | Blueprint / Pitch Claim | Status Before P3 | Action in P3 |
| --- | --- | --- | --- |
| **Budget Mode & Protein-per-Rupee** | Student-set daily budget, best meal under ₹X, protein-per-₹ ranking | Partial (`budget_max`, comparison `protein_per_100_inr`) | Add persisted `daily_budget_inr`, `budget_mode` & `rank_by="protein_per_rupee"` in recommender + UI toggle |
| **Student Routine Modes** | `exam_week`, `gym_day`, `late_night`, `mess_closed` shifting meal scoring | Missing (`goal` static only) | Add `ROUTINE_MODE_WEIGHTS` dynamically re-weighting N/P/B/T/R (Safety invariants locked) + persisted `routine_mode` selector |
| **Campus / Hostel Onboarding** | Campus, hostel/PG block, meal-timing preference profile | Partial (`campus`, `meal_timings`) | Add `hostel_or_pg` and `meal_timing_profile` (`early_bird`, `standard`, `night_owl`) in DB, API & UI |
| **Fair Split & Settle-Up Tracker** | Item + delivery + offer split + member settle-up tracking | Partial (`member_breakdown` proportional split built) | Add `payment_settled` tracker (`POST /group-orders/{id}/settle`, tracking only — no real payments) & arithmetic tests |
| **WhatsApp Shareable Invite Link** | Shareable auth-gated group-order invite link | Missing | Add unique `invite_code` on `GroupOrder`, `POST /group-orders/join/{invite_code}` (JWT required), & Copy/WhatsApp share UI |
| **Healthy Streaks & Campus Leaderboard** | Healthy-choice streaks & campus-vs-campus competition | Partial (`balanced_streak_milestone` & user leaderboard) | Add live `healthy_streak_days` tracker + `GET /rewards/campus-leaderboard` + UI leaderboard |
| **Opt-In Cross-College Circles** | Cross-campus matching using public preferences only | Partial (single-campus bias) | Add `allow_cross_college_circles` & `Circle.is_cross_college` opt-in filter (zero private allergy exposure) |
| **Mess-Closed & Exam Forecast Signals** | Demand forecaster responds to exam week & mess closures | Partial (`exam_week_flag` supported; `mess_closed_flag` missing) | Add `mess_closed_flag` to `ForecastRequest`, forecaster inference multiplier (+22% campus takeaway shift), & UI toggle |
