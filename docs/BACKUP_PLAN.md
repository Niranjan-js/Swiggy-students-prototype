# Demo Contingency & Backup Plan (`BACKUP_PLAN.md`)

Swiggy NutriCircle AI was architected specifically so **zero live stage failures** can break the demo.

---

## Scenario Matrix & Instant Fallbacks

| Failure Scenario | Built-In Automatic Recovery | Operator Action on Stage |
| --- | --- | --- |
| **Conference Wi-Fi drops / offline room** | Zero external CDNs (`React + Tailwind + SVGs` compiled locally in `frontend_react/dist`), `system-ui` typography, deterministic AI fallback, local SQLite fallback | Continue demo normally on `http://127.0.0.1:8000` — full app works 100% offline. |
| **Gemini API quota (`429`) or network timeout** | `StructuredLLMClient` trips 60s circuit breaker after bounded retries, falls back seamlessly to deterministic intent/summary/poster handlers, sets `AI: fallback` badge | Point transparently to top badge (`AI: fallback`) and explain circuit-breaker graceful degradation. |
| **Swiggy MCP HTTP unreachable / unauthorized** | `SWIGGY_MCP_MODE=sandbox_fallback` executes deterministic local menu & mock checkout reference IDs, returning `is_live_swiggy_order=false` | Keep `SANDBOX` pill visible; show `docs/SWIGGY_MCP.md` integration contract & rollback tests. |
| **Docker / Postgres / Redis offline on presentation laptop** | FastAPI auto-uses SQLite (`nutricircle.db`), in-process TTL cache, and local WebSocket connection manager while keeping Redis pub/sub cross-worker fan-out tested in CI | Run locally via `uvicorn backend.app.main:app --port 8000` and show `pytest` / CI workflow specs. |
| **Demo DB corrupted by ad-hoc clicks before judge arrives** | Non-production `POST /demo/reset` or deleting `nutricircle.db` + restarting cleanly re-seeds all 227 dishes, 16 circles, 9 personas, and 6 events | Run: `Invoke-RestMethod -Method Post http://127.0.0.1:8000/demo/reset` and reload page. |
| **Microphone / speaker disabled** | Confetti canvas renders visually; AudioContext errors are caught silently without breaking confirmation flow | Narrate confirmation modal (`Order Confirmed!`) and Reward AI ledger entry. |
