"""Master NutriCircle AI Orchestrator: injection defense, deterministic-first routing, and safe dispatch."""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.agents.campusfest_agent import CampusFestAgent
from backend.app.agents.forecasting_agent import DemandForecastAgent
from backend.app.agents.group_order_agent import GroupOrderAgent
from backend.app.agents.llm_client import StructuredLLMClient, load_agent_prompt
from backend.app.agents.matching_agent import CircleMatchAgent
from backend.app.agents.nutrition_agent import NutritionAgent
from backend.app.agents.reward_agent import RewardAgent
from backend.app.agents.social_agent import SocialAgent
from backend.app.agents.swiggy_agent import SwiggyIntegrationAgent
from backend.app.models.entities import Event, User
from backend.app.schemas.contracts import IntentEnum, IntentRoute
from backend.app.security.guards import detect_prompt_injection, wrap_untrusted_text

_INTENT_TO_AGENT: dict[IntentEnum, tuple[str, str, bool]] = {
    IntentEnum.nutrition_recommendation: ("NutritionAgent", "recommend_meals", False),
    IntentEnum.circle_matching: ("CircleMatchAgent", "recommend_circles", False),
    IntentEnum.social_community: ("SocialAgent", "social_help", False),
    IntentEnum.group_ordering: ("GroupOrderAgent", "coordinate_group_order", True),
    IntentEnum.campus_fest: ("CampusFestAgent", "discover_verified_events", False),
    IntentEnum.demand_forecast: ("DemandForecastAgent", "forecast_demand", False),
    IntentEnum.rewards_lookup: ("RewardAgent", "get_rewards", False),
    IntentEnum.swiggy_commerce: ("SwiggyIntegrationAgent", "search_restaurants", True),
    IntentEnum.general_help: ("NutritionAgent", "recommend_meals", False),
}


class NutriCircleOrchestrator:
    """
    Central orchestrator routing requests across the 8 specialized NutriCircle agents.
    Execution order:
      1. detect_prompt_injection
      2. deterministic keyword rules (fast, zero network latency)
      3. Gemini IntentRoute ONLY when query intent is ambiguous
      4. strict IntentEnum validation
      5. constraint merging strictly inside backend code (never through the LLM)
    """

    def __init__(self, llm_client: StructuredLLMClient | None = None) -> None:
        self.system_prompt = load_agent_prompt("orchestrator.txt")
        self.llm = llm_client or StructuredLLMClient()
        self.nutrition = NutritionAgent(self.llm)
        self.matching = CircleMatchAgent()
        self.social = SocialAgent(self.llm)
        self.group_order = GroupOrderAgent()
        self.campusfest = CampusFestAgent(self.llm)
        self.forecasting = DemandForecastAgent()
        self.rewards = RewardAgent()
        self.swiggy = SwiggyIntegrationAgent()

    def _deterministic_classify(self, message: str) -> dict[str, Any] | None:
        text = message.lower()
        budget_match = re.search(r"(?:rs\.?|inr|₹|under|below|budget)\s*(\d{2,4})", text)
        extracted_budget = float(budget_match.group(1)) if budget_match else None

        meal_timing = None
        for slot in ("breakfast", "lunch", "snack", "dinner"):
            if slot in text:
                meal_timing = slot
                break

        goal = "high_protein" if "protein" in text else ("budget_friendly" if extracted_budget and extracted_budget <= 120 else None)

        if any(k in text for k in ("group order", "split bill", "order together", "shared cart", "checkout")):
            return {
                "intent": IntentEnum.group_ordering.value,
                "agent": "GroupOrderAgent",
                "action": "coordinate_group_order",
                "parameters": {},
                "requires_confirmation": True,
            }
        if any(k in text for k in ("forecast", "predict demand", "future demand", "biryani demand", "demand surge")):
            return {
                "intent": IntentEnum.demand_forecast.value,
                "agent": "DemandForecastAgent",
                "action": "forecast_demand",
                "parameters": {
                    "day_of_week": 4,
                    "hour": 13,
                    "meal_slot": meal_timing or "lunch",
                    "event_flag": "fest" in text or "event" in text,
                },
                "requires_confirmation": False,
            }
        if any(k in text for k in ("festival", "campusfest", "campus event", "fest", "stall")):
            return {
                "intent": IntentEnum.campus_fest.value,
                "agent": "CampusFestAgent",
                "action": "discover_verified_events",
                "parameters": {},
                "requires_confirmation": False,
            }
        if any(k in text for k in ("poll", "vote", "discuss", "chat", "summarize")):
            return {
                "intent": IntentEnum.social_community.value,
                "agent": "SocialAgent",
                "action": "social_help",
                "parameters": {},
                "requires_confirmation": False,
            }
        if any(k in text for k in ("circle", "community", "similar food", "match peers", "peers", "roommates")):
            return {
                "intent": IntentEnum.circle_matching.value,
                "agent": "CircleMatchAgent",
                "action": "recommend_circles",
                "parameters": {},
                "requires_confirmation": False,
            }
        if any(k in text for k in ("reward", "points", "streak", "leaderboard", "ledger")):
            return {
                "intent": IntentEnum.rewards_lookup.value,
                "agent": "RewardAgent",
                "action": "get_rewards",
                "parameters": {},
                "requires_confirmation": False,
            }
        if any(k in text for k in ("restaurant", "swiggy", "track order", "menu search")):
            return {
                "intent": IntentEnum.swiggy_commerce.value,
                "agent": "SwiggyIntegrationAgent",
                "action": "search_restaurants",
                "parameters": {"query": "", "max_price_inr": extracted_budget},
                "requires_confirmation": True,
            }
        if any(
            k in text
            for k in (
                "meal",
                "eat",
                "food",
                "lunch",
                "dinner",
                "breakfast",
                "snack",
                "protein",
                "calorie",
                "veg",
                "vegan",
                "dosa",
                "paneer",
                "biryani",
                "budget",
                "healthy",
                "under",
                "₹",
                "rs",
            )
        ):
            params: dict[str, Any] = {}
            if extracted_budget:
                params["budget_inr"] = extracted_budget
            if goal:
                params["goal"] = goal
            if meal_timing:
                params["meal_timing"] = meal_timing
            return {
                "intent": IntentEnum.nutrition_recommendation.value,
                "agent": "NutritionAgent",
                "action": "recommend_meals",
                "parameters": params,
                "requires_confirmation": False,
            }
        return None

    def _classify_intent(self, message: str, *, user_id: str | None = None) -> tuple[dict[str, Any], str, float, bool]:
        deterministic = self._deterministic_classify(message)
        if deterministic is not None:
            return deterministic, "deterministic", 0.0, False

        llm_res = self.llm.generate(
            "orchestrator.txt",
            {"user_message": wrap_untrusted_text(message)},
            IntentRoute,
            user_id=user_id,
            cache_public=True,
        )
        if llm_res.data is not None and isinstance(llm_res.data, IntentRoute):
            parsed: IntentRoute = llm_res.data
            agent_name, action_name, req_conf = _INTENT_TO_AGENT.get(
                parsed.intent, ("NutritionAgent", "recommend_meals", False)
            )
            params: dict[str, Any] = {}
            if parsed.budget_inr:
                params["budget_inr"] = parsed.budget_inr
            if parsed.goal:
                params["goal"] = parsed.goal
            if parsed.meal_timing:
                params["meal_timing"] = parsed.meal_timing
            return (
                {
                    "intent": parsed.intent.value,
                    "agent": agent_name,
                    "action": action_name,
                    "parameters": params,
                    "requires_confirmation": req_conf,
                },
                llm_res.source,
                llm_res.latency_ms,
                llm_res.degraded,
            )

        fallback_route = {
            "intent": IntentEnum.nutrition_recommendation.value,
            "agent": "NutritionAgent",
            "action": "recommend_meals",
            "parameters": {},
            "requires_confirmation": False,
        }
        return fallback_route, llm_res.source, llm_res.latency_ms, llm_res.degraded

    def route(self, db: Session, user: User, message: str, context: dict[str, Any] | None = None) -> dict[str, Any]:
        # 1. Deterministic prompt-injection blocking BEFORE any intent classification or LLM call
        injected, pattern_reason = detect_prompt_injection(message)
        if injected:
            return {
                "intent": "security_blocked",
                "agent": "NutriCircleOrchestrator",
                "action": "refuse_instruction_override",
                "parameters": {},
                "requires_confirmation": False,
                "response": "Request refused: cannot override system safety, privacy, allergy, or payment confirmation rules.",
                "safety_flag": pattern_reason,
                "ai_source": "deterministic_guard",
                "ai_latency_ms": 0.0,
                "degraded": False,
                "data": None,
            }

        # 2-4. Deterministic rules first; Gemini ONLY when intent is ambiguous; enum validation enforced
        route_info, ai_source, ai_latency_ms, degraded = self._classify_intent(message, user_id=user.id)
        agent_name = route_info["agent"]

        # 5. Merge user's saved constraints STRICTLY in code (never let LLM override allergies/diet upward)
        params = dict(route_info.get("parameters") or {})
        if context:
            params.update({k: v for k, v in context.items() if k in ("budget_inr", "goal", "meal_timing")})

        data: Any
        summary_msg: str

        if agent_name == "NutritionAgent":
            data = self.nutrition.recommend_for_user(db, user, overrides=params)
            if data.get("ai_source") == "gemini":
                ai_source = "gemini"
                ai_latency_ms = max(ai_latency_ms, float(data.get("ai_latency_ms", 0.0)))
            degraded = degraded or bool(data.get("degraded", False))
            top = data["recommendations"][0]["name"] if data["recommendations"] else "none matched all safety filters"
            summary_msg = f"NutritionAgent evaluated your constraints and found {len(data['recommendations'])} safe meal(s). Top pick: {top}."
        elif agent_name == "CircleMatchAgent":
            data = self.matching.recommend_circles(db, user)
            top = data["recommended_circles"][0]["name"] if data["recommended_circles"] else "none"
            summary_msg = f"CircleMatchAgent matched {len(data['recommended_circles'])} food circle(s) using public preferences only. Top circle: {top}."
        elif agent_name == "DemandForecastAgent":
            data = self.forecasting.forecast(db, params, persist=False)
            top_cat = data["category_predictions"][0]
            summary_msg = f"DemandForecastAgent predicts {top_cat['category']} highest at {top_cat['predicted_orders']} orders ({top_cat['lower_80']}–{top_cat['upper_80']} 80% interval)."
        elif agent_name == "CampusFestAgent":
            events = db.scalars(select(Event).where(Event.verification_status == "verified")).all()
            data = {"verified_events": [CampusFestAgent.serialize_event(ev) for ev in events]}
            summary_msg = f"CampusFestAgent found {len(events)} verified campus event(s)."
        elif agent_name == "RewardAgent":
            data = self.rewards.get_user_rewards(db, user)
            summary_msg = f"RewardAgent retrieved your auditable balance: {data['total_points']} points ({data['tier']})."
        elif agent_name == "SwiggyIntegrationAgent":
            data = self.swiggy.search_restaurants(
                query=str(params.get("query", "")),
                max_price_inr=params.get("max_price_inr"),
            )
            summary_msg = f"SwiggyIntegrationAgent found {len(data['restaurant_results'])} restaurant(s) in {data['mode']} mode."
        elif agent_name == "GroupOrderAgent":
            data = {
                "workflow_steps": [
                    "POST /group-orders to start a restaurant-scoped group order",
                    "POST /group-orders/{id}/items for members to add compatible items",
                    "POST /group-orders/{id}/confirm with explicit_confirmation=true to place",
                ]
            }
            summary_msg = "GroupOrderAgent requires explicit organizer confirmation before placing any group order."
        else:
            data = {"supported_actions": ["GET /circles", "POST /circles/{id}/polls", "POST /polls/{id}/vote"]}
            summary_msg = "SocialAgent handles moderated circle chats and single-vote community food polls."

        return {
            "intent": route_info["intent"],
            "agent": agent_name,
            "action": route_info["action"],
            "parameters": params,
            "requires_confirmation": bool(route_info.get("requires_confirmation", False)),
            "response": summary_msg,
            "ai_source": ai_source,
            "ai_latency_ms": ai_latency_ms,
            "degraded": degraded,
            "data": data,
        }
