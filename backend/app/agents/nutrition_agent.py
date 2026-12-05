"""Nutrition AI Agent wrapping deterministic safety filters + HybridNutritionRecommender."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.agents.llm_client import StructuredLLMClient, load_agent_prompt
from backend.app.models.entities import (
    Allergy,
    DietaryPreference,
    FoodItem,
    FoodNutrition,
    NutritionProfile,
    User,
    UserMealFeedback,
    UserProfile,
)
from backend.app.schemas.contracts import NutritionExplanation
from backend.app.security.guards import sanitize_non_clinical_text, wrap_untrusted_text
from ml.recommendation.engine import HybridNutritionRecommender, NutritionRequest


def _db_catalog_dicts(db: Session) -> list[dict[str, Any]]:
    rows = db.execute(select(FoodItem, FoodNutrition).outerjoin(FoodNutrition, FoodItem.id == FoodNutrition.item_id)).all()
    items: list[dict[str, Any]] = []
    for item, nut in rows:
        items.append(
            {
                "id": item.id,
                "name": item.name,
                "restaurant_id": item.restaurant_id,
                "restaurant_name": item.restaurant_name,
                "category": item.category,
                "cuisine": item.cuisine,
                "diet_type": item.diet_type,
                "price_inr": item.price_inr,
                "ingredients": item.ingredients,
                "allergens": item.allergens or [],
                "cross_contact_risk": item.cross_contact_risk or [],
                "ingredients_known": item.ingredients_known,
                "tags": item.tags or [],
                "meal_timings": item.meal_timings or [],
                "rating": item.rating,
                "popularity_score": item.popularity_score,
                "is_available": item.is_available,
                "calories": nut.calories if nut else None,
                "protein_g": nut.protein_g if nut else None,
                "carbs_g": nut.carbs_g if nut else None,
                "fat_g": nut.fat_g if nut else None,
                "fiber_g": nut.fiber_g if nut else None,
                "nutrition_source": nut.nutrition_source if nut else "estimated",
            }
        )
    return items


class NutritionAgent:
    """Agent 2: Safety-first nutrition recommendation and dish comparison."""

    def __init__(self, llm_client: StructuredLLMClient | None = None) -> None:
        self.system_prompt = load_agent_prompt("nutrition.txt")
        self.llm = llm_client or StructuredLLMClient()

    def recommend_for_user(
        self,
        db: Session,
        user: User,
        overrides: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        overrides = overrides or {}
        profile = db.get(UserProfile, user.id)
        diet_pref = db.scalar(select(DietaryPreference).where(DietaryPreference.user_id == user.id))
        nut_prof = db.scalar(select(NutritionProfile).where(NutritionProfile.user_id == user.id))
        allergies = db.scalars(select(Allergy.ingredient).where(Allergy.user_id == user.id)).all()

        # User's declared allergies ALWAYS remain enforced; overrides may add extra restrictions, never remove saved ones!
        saved_allergies = set(allergies)
        extra_allergies = set(overrides.get("allergies") or [])
        merged_allergies = sorted(saved_allergies | extra_allergies)

        # Build bounded Stage-2 affinity signals from UserMealFeedback (Stage-1 safety filters NEVER bypassed)
        fb_rows = db.scalars(select(UserMealFeedback).where(UserMealFeedback.user_id == user.id)).all()
        fb_buckets: dict[str, list[float]] = {}
        event_weights = {"ordered": 0.8, "thumbs_up": 0.9, "cart_add": 0.5, "click": 0.2, "view": 0.1, "dislike": -0.8, "skipped": -0.6}
        for row in fb_rows:
            sig = event_weights.get(str(row.event_type or "").lower(), 0.25)
            if row.rating is not None:
                sig = 0.5 * sig + 0.5 * ((float(row.rating) - 3.0) / 2.0)
            fb_buckets.setdefault(row.item_id, []).append(sig)
        fb_scores = {iid: round(sum(vals) / len(vals), 4) for iid, vals in fb_buckets.items() if vals}

        req = NutritionRequest(
            diet_type=overrides.get("diet_type") or (diet_pref.diet_type if diet_pref else "vegetarian"),
            allergies=merged_allergies,
            intolerances=diet_pref.restrictions if diet_pref else [],
            budget_inr=float(overrides.get("budget_inr") or (profile.budget_max if profile else 150.0)),
            goal=overrides.get("goal") or (nut_prof.primary_goal if nut_prof else "balanced"),
            protein_preference=overrides.get("protein_preference")
            or (nut_prof.protein_preference if nut_prof else "moderate"),
            preferred_cuisines=overrides.get("preferred_cuisines")
            or (profile.preferred_cuisines if profile else []),
            taste_preferences=overrides.get("taste_preferences")
            or (profile.taste_preferences if profile else []),
            meal_timing=overrides.get("meal_timing"),
            top_k=int(overrides.get("top_k") or 5),
            routine_mode=overrides.get("routine_mode") or (profile.routine_mode if profile else "standard"),
            budget_mode=bool(overrides.get("budget_mode", False)),
            rank_by=str(overrides.get("rank_by") or ("protein_per_rupee" if overrides.get("budget_mode") else "score")),
            feedback_scores=fb_scores,
            diversify_variants=bool(overrides.get("diversify_variants", True)),
        )

        catalog = _db_catalog_dicts(db)
        recommender = HybridNutritionRecommender(catalog)
        result = recommender.recommend(req)

        # Optional Gemini explanation polish: receives strictly the already-safe subset only.
        llm_summary = None
        ai_source = "fallback"
        ai_latency_ms = 0.0
        degraded = False
        dropped_hallucinated_ids: list[str] = []

        if result["recommendations"]:
            safe_subset = [
                {
                    "item_id": r["item_id"],
                    "name": r["name"],
                    "price_inr": r["price_inr"],
                    "protein_g": r.get("protein_g"),
                    "calories": r.get("calories"),
                    "nutrition_source": r.get("nutrition_source"),
                }
                for r in result["recommendations"][:5]
            ]
            safe_ids = {r["item_id"] for r in safe_subset}
            safe_query = wrap_untrusted_text(str(overrides.get("natural_query") or ""), "USER_QUERY")
            llm_res = self.llm.generate(
                "nutrition.txt",
                {
                    "goal": req.goal,
                    "diet_type": req.diet_type,
                    "budget_inr": req.budget_inr,
                    "user_query_untrusted": safe_query,
                    "safe_recommendations": safe_subset,
                },
                NutritionExplanation,
                user_id=user.id,
                cache_public=False,
            )
            ai_source = llm_res.source
            ai_latency_ms = llm_res.latency_ms
            degraded = llm_res.degraded
            if llm_res.data is not None and isinstance(llm_res.data, NutritionExplanation):
                valid_exps: list[str] = []
                for entry in llm_res.data.item_explanations:
                    if entry.item_id not in safe_ids:
                        dropped_hallucinated_ids.append(entry.item_id)
                        continue
                    valid_exps.append(sanitize_non_clinical_text(entry.explanation))
                if valid_exps:
                    llm_summary = valid_exps

        return {
            "agent": "NutritionAgent",
            "applied_constraints": {
                "diet_type": req.diet_type,
                "allergies_enforced": merged_allergies,
                "budget_inr": req.budget_inr,
                "goal": req.goal,
                "protein_preference": req.protein_preference,
            },
            "recommendations": result["recommendations"],
            "total_eligible": result.get("total_eligible", 0),
            "excluded_items": result["excluded_items"],
            "nutrition_estimates": result["nutrition_estimates"],
            "missing_information": result["missing_information"],
            "explanations": llm_summary or result["explanations"],
            "ai_source": ai_source,
            "ai_latency_ms": ai_latency_ms,
            "degraded": degraded,
            "dropped_hallucinated_ids": dropped_hallucinated_ids,
            "safety_warnings": result["safety_warnings"],
            "scoring_formula": result["scoring_formula"],
            "is_synthetic": True,
            "data_origin": "synthetic_campus_catalog_v2",
            "disclaimer": "Engineering weights for food discovery only; not medical or clinical dietary advice.",
        }

    def compare_dishes(self, db: Session, item_ids: list[str]) -> dict[str, Any]:
        catalog = _db_catalog_dicts(db)
        recommender = HybridNutritionRecommender(catalog)
        return recommender.compare_dishes(item_ids)

    def build_daily_meal_plan(
        self,
        db: Session,
        user: User,
        daily_budget_inr: float = 350.0,
    ) -> dict[str, Any]:
        profile = db.get(UserProfile, user.id)
        diet_pref = db.scalar(select(DietaryPreference).where(DietaryPreference.user_id == user.id))
        nut_prof = db.scalar(select(NutritionProfile).where(NutritionProfile.user_id == user.id))
        allergies = db.scalars(select(Allergy.ingredient).where(Allergy.user_id == user.id)).all()

        req = NutritionRequest(
            diet_type=diet_pref.diet_type if diet_pref else "vegetarian",
            allergies=list(allergies),
            intolerances=diet_pref.restrictions if diet_pref else [],
            budget_inr=float(profile.budget_max if profile else 150.0),
            goal=nut_prof.primary_goal if nut_prof else "balanced",
            protein_preference=nut_prof.protein_preference if nut_prof else "moderate",
            preferred_cuisines=list(profile.preferred_cuisines) if profile else [],
            taste_preferences=list(profile.taste_preferences) if profile else [],
        )
        recommender = HybridNutritionRecommender(_db_catalog_dicts(db))
        return recommender.build_daily_meal_plan(req, daily_budget_inr=daily_budget_inr)
