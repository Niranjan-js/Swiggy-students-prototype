# Swiggy MCP Integration & Sandbox Architecture (`SWIGGY_MCP.md`)

## Documentation Status & Mode
No partner Swiggy MCP documentation directory (`docs/swiggy_mcp/`) or OAuth bearer credentials were provided in the workspace. Per Phase 2 safety rules (never invent private partner tool payloads or credentials), **all runtime calls default to `SWIGGY_MCP_MODE=sandbox_fallback` (`local_sandbox`)** and visibly advertise `(SANDBOX)` across API payloads and the UI header badge.

## Real vs Sandbox Call Inventory
| Action | Tool Allowlist Entry | Current Mode | Production `live` Behavior |
| --- | --- | --- | --- |
| Restaurant & Menu Search (`POST /swiggy/search`) | `search_restaurants`, `get_menu` | `local_sandbox` | JSON-RPC 2.0 `tools/call` to `SWIGGY_MCP_ENDPOINT` using `SWIGGY_MCP_ACCESS_TOKEN` |
| Group Cart Cost & Offer Check | `create_or_update_cart`, `apply_offer` | Deterministic server math (`SANDBOX_OFFERS`: `CAMPUSGROUP10`, `NUTRI50`) | Server-validated cart math before JSON-RPC placement |
| Order Placement (`POST /group-orders/{id}/confirm`) | `place_order` | `local_sandbox` (`SANDBOX-ORD-...`) | Requires `explicit_confirmation=true` + unique `idempotency_key`; full DB rollback (`status="failed"`) on timeout (`504`), auth failure (`401`), or tool error (`502`) |
| Order Tracking (`GET /swiggy/orders/{id}`) | `track_order` | Local DB / Sandbox store | Proxied via JSON-RPC `track_order` when `mode=live` |

## Security Invariants Enforced
1. **Strict Allowlist (`ALLOWED_MCP_TOOLS`)**: Unallowlisted tools raise `SwiggyMCPError(403)`.
2. **Explicit Confirmation Gate**: `explicit_confirmation=False` or missing `user_confirmed=True` aborts before touching any transport.
3. **Zero LLM Write Path**: Verified by AST static tests (`test_llm_safety.py`) that neither Gemini nor any prompt agent calls `place_order` or `confirm_order`.
4. **Idempotent Replay Safety**: Re-submitting an existing `idempotency_key` returns the already-confirmed `GroupOrder` summary without firing duplicate upstream MCP transactions.
