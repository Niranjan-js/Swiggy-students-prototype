"""
Hybrid Nutrition Recommendation Engine.

Combines:
1. Deterministic hard safety filters (allergens, cross-contact risk, dietary rules,
   unknown-ingredient flagging, budget ceiling, availability).
2. Content-based TF-IDF cosine similarity (scikit-learn) over dish attributes,
   cuisines, ingredients, and tags.
3. Multi-objective weighted scoring formula from blueprint Section 3:
       S = 0.30 * N + 0.25 * P + 0.20 * B + 0.15 * T + 0.10 * R
   where N=nutrition suitability, P=personal preference match, B=budget suitability,
   T=taste preference, R=user rating.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from ml.datasets.campus_data import FOOD_CATALOG

# Canonical allergen normalization map so variants like "peanut", "groundnut", "milk"
# are caught deterministically.
ALLERGEN_ALIASES: dict[str, str] = {
    "peanut": "peanuts",
    "peanuts": "peanuts",
    "groundnut": "peanuts",
    "groundnuts": "peanuts",
    "milk": "dairy",
    "lactose": "dairy",
    "dairy": "dairy",
    "cheese": "dairy",
    "paneer": "dairy",
    "butter": "dairy",
    "curd": "dairy",
    "yogurt": "dairy",
    "wheat": "gluten",
    "gluten": "gluten",
    "soy": "soy",
    "soya": "soy",
    "soybean": "soy",
    "egg": "eggs",
    "eggs": "eggs",
    "nut": "tree_nuts",
    "nuts": "tree_nuts",
    "tree_nut": "tree_nuts",
    "tree_nuts": "tree_nuts",
    "almond": "tree_nuts",
    "cashew": "tree_nuts",
    "sesame": "sesame",
    "tahini": "sesame",
    "fish": "fish",
    "shellfish": "shellfish",
    "shrimp": "shellfish",
    "prawn": "shellfish",
}

DIET_HIERARCHY: dict[str, set[str]] = {
    "vegan": {"vegan"},
    "vegetarian": {"vegan", "vegetarian"},
    "eggetarian": {"vegan", "vegetarian", "eggetarian"},
    "non_vegetarian": {"vegan", "vegetarian", "eggetarian", "non_vegetarian"},
}

GOAL_TARGET_PROFILES: dict[str, dict[str, float]] = {
    "high_protein": {"target_kcal": 450.0, "min_protein_g": 20.0, "protein_weight": 0.65, "fiber_weight": 0.15, "kcal_weight": 0.20},
    "balanced": {"target_kcal": 450.0, "min_protein_g": 14.0, "protein_weight": 0.40, "fiber_weight": 0.25, "kcal_weight": 0.35},
    "fitness": {"target_kcal": 420.0, "min_protein_g": 22.0, "protein_weight": 0.60, "fiber_weight": 0.20, "kcal_weight": 0.20},
    "light_meal": {"target_kcal": 340.0, "min_protein_g": 10.0, "protein_weight": 0.25, "fiber_weight": 0.30, "kcal_weight": 0.45},
    "energy": {"target_kcal": 520.0, "min_protein_g": 12.0, "protein_weight": 0.30, "fiber_weight": 0.20, "kcal_weight": 0.50},
    "budget_friendly": {"target_kcal": 440.0, "min_protein_g": 12.0, "protein_weight": 0.40, "fiber_weight": 0.25, "kcal_weight": 0.35},
}

# Routine mode weights (N, P, B, T, R) — Stage-1 safety filters are ALWAYS untouched
ROUTINE_MODE_WEIGHTS: dict[str, tuple[float, float, float, float, float]] = {
    "standard": (0.30, 0.25, 0.20, 0.15, 0.10),
    "gym_day": (0.42, 0.20, 0.15, 0.13, 0.10),
    "exam_week": (0.32, 0.20, 0.28, 0.10, 0.10),
    "late_night": (0.20, 0.20, 0.30, 0.20, 0.10),
    "mess_closed": (0.25, 0.20, 0.35, 0.10, 0.10),
}


def normalize_allergens(raw_allergens: list[str] | None) -> set[str]:
    """Normalize user or dish allergen labels to canonical tokens."""
    if not raw_allergens:
        return set()
    normalized: set[str] = set()
    for token in raw_allergens:
        cleaned = str(token).strip().lower().replace("-", "_").replace(" ", "_")
        if not cleaned:
            continue
        normalized.add(ALLERGEN_ALIASES.get(cleaned, cleaned))
    return normalized


def normalize_diet(diet_type: str | None) -> str:
    """Normalize declared diet preference."""
    if not diet_type:
        return "non_vegetarian"
    cleaned = str(diet_type).strip().lower().replace("-", "_").replace(" ", "_")
    aliases = {
        "veg": "vegetarian",
        "vegetarian": "vegetarian",
        "vegan": "vegan",
        "plant_based": "vegan",
        "egg": "eggetarian",
        "eggetarian": "eggetarian",
        "non_veg": "non_vegetarian",
        "nonveg": "non_vegetarian",
        "non_vegetarian": "non_vegetarian",
        "any": "non_vegetarian",
    }
    return aliases.get(cleaned, "non_vegetarian")


@dataclass
class NutritionRequest:
    """Validated user preference vector for meal recommendation."""

    diet_type: str = "vegetarian"
    allergies: list[str] = field(default_factory=list)
    intolerances: list[str] = field(default_factory=list)
    budget_inr: float = 150.0
    goal: str = "balanced"
    protein_preference: str = "higher"  # standard | moderate | higher
    preferred_cuisines: list[str] = field(default_factory=list)
    taste_preferences: list[str] = field(default_factory=list)
    meal_timing: str | None = None
    top_k: int = 5
    include_unknown_ingredients_when_no_allergies: bool = True
    routine_mode: str = "standard"
    budget_mode: bool = False
    rank_by: str = "score"  # score | protein_per_rupee
    feedback_scores: dict[str, float] = field(default_factory=dict)  # Stage-2 only, [-1.0, 1.0]
    diversify_variants: bool = False


class HybridNutritionRecommender:
    """
    Production-safe hybrid recommender combining deterministic safety filtering
    with TF-IDF content similarity and multi-objective nutrition scoring.
    """

    def __init__(self, catalog: list[dict[str, Any]] | None = None) -> None:
        self.catalog: list[dict[str, Any]] = list(catalog or FOOD_CATALOG)
        self._vectorizer = TfidfVectorizer(ngram_range=(1, 2), lowercase=True)
        self._item_matrix = self._fit_catalog_vectors(self.catalog)

    @staticmethod
    def _item_to_document(item: dict[str, Any]) -> str:
        ingredients = item.get("ingredients") or []
        tags = item.get("tags") or []
        timings = item.get("meal_timings") or []
        parts = [
            str(item.get("name", "")),
            str(item.get("category", "")),
            str(item.get("cuisine", "")),
            str(item.get("diet_type", "")),
            " ".join(str(t) for t in tags),
            " ".join(str(i) for i in ingredients),
            " ".join(str(m) for m in timings),
        ]
        return " ".join(parts).lower()

    def _fit_catalog_vectors(self, catalog: list[dict[str, Any]]):
        if not catalog:
            return None
        docs = [self._item_to_document(item) for item in catalog]
        return self._vectorizer.fit_transform(docs)

    def _build_user_query(self, req: NutritionRequest) -> str:
        tokens: list[str] = [
            normalize_diet(req.diet_type),
            req.goal.lower(),
        ]
        if req.protein_preference.lower() in ("high", "higher"):
            tokens.extend(["high_protein", "high_protein", "protein"])
        tokens.extend(c.lower() for c in req.preferred_cuisines)
        tokens.extend(t.lower() for t in req.taste_preferences)
        if req.meal_timing:
            tokens.append(req.meal_timing.lower())
        return " ".join(tokens)

    @staticmethod
    def _ingredient_allergen_scan(item: dict[str, Any], restricted: set[str]) -> set[str]:
        """Cross-check raw ingredient names against restricted allergen aliases."""
        found: set[str] = set()
        ingredients = item.get("ingredients") or []
        for ing in ingredients:
            ing_lower = str(ing).lower()
            for alias, canonical in ALLERGEN_ALIASES.items():
                if canonical in restricted and alias in ing_lower:
                    found.add(canonical)
        return found

    @staticmethod
    def _compute_nutrition_score(item: dict[str, Any], req: NutritionRequest) -> tuple[float, list[str]]:
        """Compute N in [0, 1] without fabricating missing nutrition facts."""
        notes: list[str] = []
        calories = item.get("calories")
        protein_g = item.get("protein_g")
        fiber_g = item.get("fiber_g")

        if calories is None or protein_g is None:
            notes.append("Nutrition values unavailable; neutral nutrition score applied.")
            return 0.35, notes

        goal_key = req.goal.lower().strip()
        profile = GOAL_TARGET_PROFILES.get(goal_key, GOAL_TARGET_PROFILES["balanced"])

        min_protein = profile["min_protein_g"]
        if req.protein_preference.lower() in ("high", "higher"):
            min_protein = max(min_protein, 20.0)
        elif req.protein_preference.lower() == "moderate":
            min_protein = max(min_protein, 14.0)

        # Protein adequacy + protein density bonus
        protein_ratio = min(1.0, float(protein_g) / max(min_protein, 1.0))
        protein_density = min(1.0, (float(protein_g) / max(float(calories), 1.0) * 100.0) / 7.5)
        protein_component = 0.70 * protein_ratio + 0.30 * protein_density

        # Calorie proximity Gaussian curve around goal target
        target_kcal = profile["target_kcal"]
        kcal_diff = abs(float(calories) - target_kcal)
        kcal_component = math.exp(-((kcal_diff / 190.0) ** 2))

        # Fiber contribution
        fiber_val = float(fiber_g) if fiber_g is not None else 3.0
        fiber_component = min(1.0, fiber_val / 9.0)

        n_score = (
            profile["protein_weight"] * protein_component
            + profile["kcal_weight"] * kcal_component
            + profile["fiber_weight"] * fiber_component
        )
        return round(float(np.clip(n_score, 0.0, 1.0)), 4), notes

    @staticmethod
    def _compute_budget_score(price: float, budget: float) -> float:
        """Compute B in [0, 1] for items already verified <= budget."""
        if budget <= 0:
            return 0.0
        ratio = price / budget
        # Rewards comfortable headroom while avoiding extreme penalty for fair-priced meals
        score = 1.0 - 0.45 * ratio
        return round(float(np.clip(score, 0.0, 1.0)), 4)

    @staticmethod
    def _compute_taste_score(item: dict[str, Any], req: NutritionRequest, tfidf_sim: float) -> float:
        """Compute T in [0, 1] from explicit taste tags + TF-IDF similarity."""
        item_tags = {str(t).lower() for t in (item.get("tags") or [])}
        wanted_tags = {str(t).lower() for t in req.taste_preferences}
        if not wanted_tags:
            tag_overlap = 0.60 if "balanced" in item_tags or "comfort" in item_tags else 0.45
        else:
            tag_overlap = len(item_tags & wanted_tags) / len(wanted_tags)

        timing_bonus = 1.0
        if req.meal_timing:
            timings = {str(m).lower() for m in (item.get("meal_timings") or [])}
            timing_bonus = 1.0 if req.meal_timing.lower() in timings else 0.55

        t_score = (0.55 * tag_overlap + 0.45 * min(1.0, tfidf_sim * 1.8)) * timing_bonus
        return round(float(np.clip(t_score, 0.0, 1.0)), 4)

    def recommend(self, req: NutritionRequest) -> dict[str, Any]:
        """
        Run deterministic safety filtering + hybrid scoring and return structured
        recommendations, exclusions, nutrition estimates, missing info, and safety warnings.
        """
        user_diet = normalize_diet(req.diet_type)
        allowed_diets = DIET_HIERARCHY.get(user_diet, DIET_HIERARCHY["non_vegetarian"])
        restricted_allergens = normalize_allergens(req.allergies) | normalize_allergens(req.intolerances)

        recommendations: list[dict[str, Any]] = []
        excluded_items: list[dict[str, Any]] = []
        nutrition_estimates: list[dict[str, Any]] = []
        missing_information: list[dict[str, Any]] = []
        safety_warnings: list[str] = []

        if not self.catalog:
            return {
                "recommendations": [],
                "excluded_items": [],
                "nutrition_estimates": [],
                "missing_information": [{"issue": "No menu items available in catalog."}],
                "explanations": [],
                "safety_warnings": ["Menu catalog is empty."],
                "scoring_formula": "S = 0.30*N + 0.25*P + 0.20*B + 0.15*T + 0.10*R",
            }

        query_vec = self._vectorizer.transform([self._build_user_query(req)])
        tfidf_sims = cosine_similarity(query_vec, self._item_matrix).flatten()

        for idx, item in enumerate(self.catalog):
            item_id = item["id"]
            item_name = item["name"]

            # 1. Availability check
            if not item.get("is_available", True):
                excluded_items.append(
                    {"item_id": item_id, "name": item_name, "reason": "Currently unavailable"}
                )
                continue

            # 2. Hard dietary check
            item_diet = normalize_diet(item.get("diet_type"))
            if item_diet not in allowed_diets:
                excluded_items.append(
                    {
                        "item_id": item_id,
                        "name": item_name,
                        "reason": f"Dietary mismatch: item is {item_diet}, user requires {user_diet}",
                    }
                )
                continue

            # 3. Record missing ingredient disclosure before hard filters so transparency is complete
            ingredients_known = bool(item.get("ingredients_known", True))
            if not ingredients_known:
                missing_information.append(
                    {
                        "item_id": item_id,
                        "name": item_name,
                        "missing_fields": ["complete_ingredients", "allergen_verification"],
                        "message": "Full ingredient list is unknown; cross-contact and hidden allergens cannot be ruled out.",
                    }
                )

            # 4. Hard allergen & cross-contact check
            item_allergens = normalize_allergens(item.get("allergens"))
            cross_contact = normalize_allergens(item.get("cross_contact_risk"))
            ingredient_hits = self._ingredient_allergen_scan(item, restricted_allergens)
            conflicting = (item_allergens | cross_contact | ingredient_hits) & restricted_allergens
            if conflicting:
                excluded_items.append(
                    {
                        "item_id": item_id,
                        "name": item_name,
                        "reason": f"Contains or risks restricted allergen(s): {', '.join(sorted(conflicting))}",
                    }
                )
                continue

            # 5. Unknown ingredients safety guard
            if not ingredients_known:
                if restricted_allergens or user_diet in ("vegan", "vegetarian"):
                    excluded_items.append(
                        {
                            "item_id": item_id,
                            "name": item_name,
                            "reason": "Ingredients unknown — excluded to protect declared allergy/dietary constraints",
                        }
                    )
                    continue
                if not req.include_unknown_ingredients_when_no_allergies:
                    excluded_items.append(
                        {
                            "item_id": item_id,
                            "name": item_name,
                            "reason": "Ingredients unknown — filtered out by strict transparency setting",
                        }
                    )
                    continue

            # 5. Hard budget check
            price = float(item["price_inr"])
            if price > req.budget_inr:
                excluded_items.append(
                    {
                        "item_id": item_id,
                        "name": item_name,
                        "reason": f"Price ₹{price:.0f} exceeds budget ₹{req.budget_inr:.0f}",
                    }
                )
                continue

            # 6. Check missing nutrition fields without inventing them
            if item.get("calories") is None or item.get("protein_g") is None:
                missing_information.append(
                    {
                        "item_id": item_id,
                        "name": item_name,
                        "missing_fields": ["calories", "protein_g"],
                        "message": "Nutrition values were not supplied by restaurant menu.",
                    }
                )

            # 7. Hybrid scoring: S = 0.30*N + 0.25*P + 0.20*B + 0.15*T + 0.10*R
            tfidf_sim = float(tfidf_sims[idx])
            n_score, n_notes = self._compute_nutrition_score(item, req)

            cuisine_match = 1.0
            if req.preferred_cuisines:
                wanted_cuisines = {c.lower() for c in req.preferred_cuisines}
                cuisine_match = 1.0 if str(item.get("cuisine", "")).lower() in wanted_cuisines else 0.35

            diet_exact_bonus = 1.0 if item_diet == user_diet else 0.80
            p_score = round(
                float(np.clip(0.45 * min(1.0, tfidf_sim * 1.9) + 0.35 * cuisine_match + 0.20 * diet_exact_bonus, 0.0, 1.0)),
                4,
            )
            b_score = self._compute_budget_score(price, req.budget_inr)
            t_score = self._compute_taste_score(item, req, tfidf_sim)
            rating_val = float(item.get("rating", 4.0))
            r_score = round(float(np.clip((rating_val - 1.0) / 4.0, 0.0, 1.0)), 4)

            routine_key = (req.routine_mode or "standard").strip().lower()
            w_n, w_p, w_b, w_t, w_r = ROUTINE_MODE_WEIGHTS.get(routine_key, ROUTINE_MODE_WEIGHTS["standard"])
            if req.budget_mode:
                w_b = min(0.50, w_b + 0.15)
                w_p = max(0.10, w_p - 0.10)
                w_t = max(0.05, w_t - 0.05)

            raw_fb = float(req.feedback_scores.get(item_id, 0.0))
            fb_delta = round(0.06 * float(np.clip(raw_fb, -1.0, 1.0)), 4)

            total_score = round(
                float(np.clip(w_n * n_score + w_p * p_score + w_b * b_score + w_t * t_score + w_r * r_score + fb_delta, 0.0, 1.0)),
                4,
            )
            prot_val = item.get("protein_g")
            protein_per_100_inr = round((float(prot_val) / price) * 100.0, 2) if (prot_val is not None and price > 0) else 0.0

            nutrition_source = item.get("nutrition_source", "estimated")
            if nutrition_source != "verified_menu":
                nutrition_estimates.append(
                    {
                        "item_id": item_id,
                        "name": item_name,
                        "calories": item.get("calories"),
                        "protein_g": item.get("protein_g"),
                        "source": nutrition_source,
                        "note": "Estimated values only; verify with restaurant before ordering.",
                    }
                )

            reasons: list[str] = []
            if item.get("protein_g") is not None:
                reasons.append(f"{item['protein_g']:.1f}g protein / {item.get('calories')} kcal ({nutrition_source})")
            reasons.append(f"₹{price:.0f} within ₹{req.budget_inr:.0f} budget")
            reasons.append(f"Diet compatible ({item_diet})")
            if restricted_allergens:
                reasons.append(f"Excluded allergens verified absent: {', '.join(sorted(restricted_allergens))}")
            if not ingredients_known:
                reasons.append("WARNING: Full ingredient list unavailable")
            if fb_delta > 0.01:
                reasons.append("Boosted by your positive meal feedback (applied after safety filters)")
            reasons.extend(n_notes)

            recommendations.append(
                {
                    "item_id": item_id,
                    "name": item_name,
                    "restaurant_id": item["restaurant_id"],
                    "restaurant_name": item["restaurant_name"],
                    "category": item["category"],
                    "cuisine": item["cuisine"],
                    "diet_type": item_diet,
                    "price_inr": price,
                    "calories": item.get("calories"),
                    "protein_g": item.get("protein_g"),
                    "carbs_g": item.get("carbs_g"),
                    "fat_g": item.get("fat_g"),
                    "fiber_g": item.get("fiber_g"),
                    "nutrition_source": nutrition_source,
                    "ingredients_known": ingredients_known,
                    "allergens": sorted(item_allergens),
                    "rating": rating_val,
                    "protein_per_100_inr": protein_per_100_inr,
                    "routine_mode": routine_key,
                    "score": total_score,
                    "score_breakdown": {
                        "nutrition_N": n_score,
                        "preference_P": p_score,
                        "budget_B": b_score,
                        "taste_T": t_score,
                        "rating_R": r_score,
                        "feedback_delta": fb_delta,
                    },
                    "explanation": "; ".join(reasons),
                }
            )

        if req.rank_by == "protein_per_rupee" or req.budget_mode:
            recommendations.sort(
                key=lambda r: (r["protein_per_100_inr"], r["score"], -r["price_inr"]),
                reverse=True,
            )
        else:
            recommendations.sort(key=lambda r: (r["score"], r.get("protein_g") or 0.0, -r["price_inr"]), reverse=True)

        limit = max(1, req.top_k)
        if req.diversify_variants:
            seen_families: set[str] = set()
            primary_picks: list[dict[str, Any]] = []
            overflow_picks: list[dict[str, Any]] = []
            for rec in recommendations:
                fam = rec["name"].split(" (")[0].strip().lower()
                if fam not in seen_families:
                    seen_families.add(fam)
                    primary_picks.append(rec)
                else:
                    overflow_picks.append(rec)
            top_recs = (primary_picks + overflow_picks)[:limit]
        else:
            top_recs = recommendations[:limit]

        if restricted_allergens:
            safety_warnings.append(
                "Allergy filter applied deterministically before ranking; confirm kitchen cross-contact procedures for severe allergies."
            )
        if any(not r["ingredients_known"] for r in top_recs):
            safety_warnings.append(
                "One or more items have unverified ingredients; check missing_information before ordering."
            )
        if not top_recs:
            safety_warnings.append(
                "No menu items satisfied all hard dietary, allergen, and budget constraints."
            )

        return {
            "recommendations": top_recs,
            "total_eligible": len(recommendations),
            "excluded_items": excluded_items,
            "nutrition_estimates": nutrition_estimates,
            "missing_information": missing_information,
            "explanations": [
                {"item_id": r["item_id"], "name": r["name"], "why": r["explanation"]}
                for r in top_recs
            ],
            "safety_warnings": safety_warnings,
            "scoring_formula": "S = 0.30*N + 0.25*P + 0.20*B + 0.15*T + 0.10*R (engineering weights)",
        }

    def compare_dishes(self, item_ids: list[str]) -> dict[str, Any]:
        """Compare 2+ dishes side-by-side on price, verified macros, and dietary tags."""
        lookup = {item["id"]: item for item in self.catalog}
        found = [lookup[i] for i in item_ids if i in lookup]
        missing_ids = [i for i in item_ids if i not in lookup]
        compared = [
            {
                "item_id": item["id"],
                "name": item["name"],
                "restaurant_name": item["restaurant_name"],
                "price_inr": item["price_inr"],
                "diet_type": item["diet_type"],
                "calories": item.get("calories"),
                "protein_g": item.get("protein_g"),
                "protein_per_100_inr": (
                    round((item["protein_g"] / item["price_inr"]) * 100.0, 2)
                    if item.get("protein_g") is not None and item["price_inr"] > 0
                    else None
                ),
                "fiber_g": item.get("fiber_g"),
                "allergens": item.get("allergens", []),
                "ingredients_known": item.get("ingredients_known", True),
                "nutrition_source": item.get("nutrition_source", "estimated"),
                "rating": item.get("rating"),
            }
            for item in found
        ]
        return {
            "items": compared,
            "missing_item_ids": missing_ids,
            "best_protein_value": (
                max(
                    (c for c in compared if c["protein_per_100_inr"] is not None),
                    key=lambda c: c["protein_per_100_inr"],
                    default=None,
                )
            ),
        }

    def build_daily_meal_plan(
        self,
        req: NutritionRequest,
        daily_budget_inr: float = 350.0,
    ) -> dict[str, Any]:
        """Construct a safe Breakfast + Lunch + Dinner daily meal plan within total daily budget."""
        slots = [
            ("breakfast", 0.25),
            ("lunch", 0.40),
            ("dinner", 0.35),
        ]
        chosen: list[dict[str, Any]] = []
        used_ids: set[str] = set()
        remaining_budget = float(daily_budget_inr)

        for slot_name, budget_share in slots:
            slot_budget = max(req.budget_inr, round(daily_budget_inr * budget_share, 2))
            slot_budget = min(slot_budget, remaining_budget) if remaining_budget > 0 else slot_budget
            slot_req = NutritionRequest(
                diet_type=req.diet_type,
                allergies=req.allergies,
                intolerances=req.intolerances,
                budget_inr=max(60.0, slot_budget),
                goal=req.goal,
                protein_preference=req.protein_preference,
                preferred_cuisines=req.preferred_cuisines,
                taste_preferences=req.taste_preferences,
                meal_timing=slot_name,
                top_k=6,
            )
            res = self.recommend(slot_req)
            pick = next((r for r in res["recommendations"] if r["item_id"] not in used_ids), None)
            if pick is None and res["recommendations"]:
                pick = res["recommendations"][0]
            if pick is not None:
                used_ids.add(pick["item_id"])
                remaining_budget = max(0.0, remaining_budget - pick["price_inr"])
                chosen.append({"meal_slot": slot_name, **pick})

        total_price = round(sum(c["price_inr"] for c in chosen), 2)
        total_protein = round(sum(float(c.get("protein_g") or 0.0) for c in chosen), 1)
        total_calories = sum(int(c.get("calories") or 0) for c in chosen)
        return {
            "meals": chosen,
            "daily_totals": {
                "total_price_inr": total_price,
                "daily_budget_inr": daily_budget_inr,
                "total_protein_g": total_protein,
                "total_calories": total_calories,
                "within_budget": total_price <= daily_budget_inr,
            },
            "safety_note": "Filtered deterministically for user diet and allergies; verify kitchen cross-contact.",
        }
