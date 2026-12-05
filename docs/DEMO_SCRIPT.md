# Live Judge Demo Script (5 Minutes) — Swiggy NutriCircle AI

> **Honesty Framing Upfront:** During the live demo, keep the top status badges visible (`Synthetic Campus Data`, `Swiggy MCP (SANDBOX)` vs `(LIVE)`, and `AI: gemini` / `AI: fallback`). Never claim synthetic demand or sandbox checkout is live Swiggy production traffic.

---

## Pre-Demo Checklist (T-5 Minutes)
1. Start local server:
   `uvicorn backend.app.main:app --host 127.0.0.1 --port 8000`
2. Open two browser tabs (or normal + incognito window) to `http://127.0.0.1:8000` -> auto-bootstraps into **Arun Sharma (`IIT North Campus`)**.
3. Open Window B in incognito -> use **Demo Persona Switcher** (top-right or sign-in card) -> click **Ananya Iyer (`IIT South Campus`, Gluten-free, Exam Week)** or **Priya Menon (`IIT North Campus`, Vegan, Dairy-free)**.

---

## Minute-by-Minute Live Walkthrough

### 0:00 – 0:45 | Hook & Dashboard Overview
- **Say:** *"Most campus food apps stop at 'what do you want to eat?' Students ask four questions together: does this respect my allergies, fit my ₹150 hostel budget, connect me with peers eating safely, and split bills without awkward math?"*
- **Show:** Emerald Forest **Dashboard** (`Today's Nutrition Summary`):
  - Highlight deterministic hard filter badge (`No peanuts • ₹150 cap`), `Synthetic Campus Data` pill, and `Swiggy MCP (SANDBOX)` pill.
  - Type into **NutriCircle AI Orchestrator**: *"veg high protein lunch under 150"* -> explain deterministic-first intent routing + structured JSON fallback/Gemini polish.

### 0:45 – 1:45 | Feature 1: Deterministic Stage-1 Safety & Budget Mode (`Nutrition AI`)
- **Click:** `Nutrition AI` in sidebar.
- **Show:** Switch **Routine Mode** from `Standard` -> `Exam Week` -> `Budget Mode (Protein / ₹100) ON` -> show dishes re-rank dynamically by protein value per ₹100.
- **Scroll down to `Deterministically Excluded Dishes`:** Point at **Spicy Peanut Satay Tofu Bowl** and **Chicken Biryani** blocked *before* AI scoring ever sees them.
- **Click:** `Daily Meal Plan` -> builds a complete Breakfast + Lunch + Dinner plan inside Arun's daily cap.

### 1:45 – 2:45 | Feature 2 & 3: Privacy-Safe Circles + Live WebSocket Chat & Polls (`Circles`)
- **Click:** `Circles` in both Browser A (Arun) and Browser B (Priya).
- **Point out the Privacy Banner:** `Circle matching uses cuisine, diet scope & budget only — allergies & medical data NEVER enter feature vectors`.
- **Action:** Join `Veggie Circle` -> Arun sends a live chat message -> appears instantly in Priya's window via WebSocket (backed by Redis Pub/Sub cross-worker fan-out when Redis is running).
- **Action:** Click `AI Summary` and `Suggest Polls with AI` -> show human-in-the-loop `"Use Draft"` review before publishing, then click a poll option twice to show atomic DB vote uniqueness (`409 Conflict` double-vote protection).

### 2:45 – 3:45 | Feature 4 & 6: Collaborative Group Order, Explicit Confirmation & Rewards (`Group Order` + `Reward AI`)
- **Click:** `Group Order`.
- **Show:** `CAMPUSGROUP10` discount rule (`10% off at ₹500+`), Shareable Invite Code (`Copy` / `WhatsApp` button), per-student Fair Split breakdown, and `Mark Settled`.
- **Action:** Both participants toggle **Ready** -> click **Explicitly Confirm & Place Group Order** -> point out that **no LLM or chat prompt has a code path to `/confirm`**.
- **Celebration:** Confetti burst + Web Audio chime + `Order Confirmed!` modal showing `Swiggy MCP SANDBOX` reference ID.
- **Click:** `Reward AI` -> show append-only idempotent ledger (`group_order_organized`), Healthy Meal Streak, Campus Challenge Leaderboard, and live **Safety Invariants (100%) vs Synthetic ML Benchmark (`NDCG@5`, Conformal Coverage)** panel.

### 3:45 – 5:00 | Feature 5: CampusFest AI, Poster Extraction & Conformal Forecast (`CampusFest`)
- **Click:** `CampusFest`.
- **Show:** `Spectrum Cultural Fest 2026` (verified organizer stalls) + student-submitted `proposed` event.
- **Action:** Paste a campus stall notice into **AI Poster Event Extractor** -> show that extracted drafts **always land as `proposed`** (`status=proposed`) requiring organizer approval.
- **Action:** Toggle **`Hostel Mess Closed (+22%)`** + `Exam Week` in **Organizer Demand Forecast** -> show `ExtraTrees` category predictions with **out-of-fold split-conformal 80% prediction bands (`83.7%` calibrated coverage on held-out synthetic data)**.
