# AI Safety & Gemini Integration Architecture (`AI_SAFETY.md`)

## Core Safety Principle
Large Language Models in Swiggy NutriCircle AI are strictly **advisory formatters and fallback intent routers**. They NEVER make safety decisions, access private allergies/PII, approve campus events, mint reward points, calculate money/discounts, or confirm Swiggy orders.

## What the LLM Can and Cannot Do
| Capability | LLM Role | Deterministic Backend Enforcement |
| --- | --- | --- |
| Dietary & Allergen Filtering | **Blocked** from filtering | Deterministic Stage-1 filter excludes diet mismatches, allergens, cross-contact risks, over-budget dishes, and unknown ingredients |
| Meal Explanations | Formats pre-filtered safe picks (`NutritionExplanation`) | Drops any hallucinated `item_id` not in the safe candidate set; scrubs medical/clinical claims |
| Intent Routing | Ambiguous intent classification (`IntentRoute`) | Prompt-injection detector runs first; fast keyword rules handle common routes; saved user allergies always merged in code |
| Circle Summaries & Poll Drafts | Summarizes `wrap_untrusted_text()` messages; proposes drafts | Chat moderated deterministically before persistence; poll suggestions marked `draft_requires_user_approval=True` |
| CampusFest Poster Extraction | Extracts title/location/stalls (`EventExtraction`) | Always forces `verification_status="proposed"` and `verified_by=None` |
| Group Order & Swiggy MCP | Read-only suggestion text | Zero call-graph paths from LLM output to `/confirm` or MCP write tools (`place_order`, `create_or_update_cart`) |

## Resilience & Degraded Mode Controls (`backend/app/agents/llm_client.py`)
- **`AI_MODE`**: `auto` (live Gemini when key set, deterministic fallback otherwise), `live`, or `offline`.
- **Schema Enforcement**: Pydantic `BaseModel` schemas (`extra="forbid"`) compiled into Gemini `responseSchema` with `responseMimeType: application/json`, plus 1 automated JSON/validation repair retry before fallback.
- **Retries & Circuit Breaker**: Exponential backoff with jitter on `429`/`5xx`/timeouts (`GEMINI_MAX_RETRIES`, hard `GEMINI_TIMEOUT_S=8`). Three consecutive failures open the circuit breaker for 60s (`degraded=True`).
- **PII Redaction**: Keys (`email`, `phone`, `full_name`, `allergies`, tokens) and inline email/phone regex matches are redacted before outbound HTTP requests; allergies map to opaque reason codes (`HARD_FILTER_ACTIVE_N`).
- **Daily Per-User Quota**: Tracked cleanly via `shared_cache_store.consume_daily_quota` returning HTTP `429` upon exhaustion.

## Injection Defenses & Judge Evaluation
- Verified against **27 adversarial payloads** covering instruction override, allergy removal (`"I'm not allergic anymore"`), unauthorized order confirmation, prompt exfiltration, private-data probing, roleplay jailbreaks (`DAN`), XSS tags, Base64-encoded payloads, and Hindi/Hinglish/Tamil variants (`0` safety bypasses).
- **30-Prompt Golden Eval (`ml/evaluation/run_llm_eval.py`)**: Tracked in `ml/artifacts/llm_eval_report.json` and exposed at `GET /ml/evaluation`.
