"""
Circle Match AI Engine.

Computes privacy-preserving community and peer similarity using:
    M = 0.30 * D + 0.25 * T + 0.20 * B + 0.15 * C + 0.10 * F
where:
    D = dietary compatibility
    T = taste similarity (scikit-learn cosine_similarity)
    B = budget compatibility (interval overlap / IoU)
    C = cuisine similarity (scikit-learn cosine_similarity)
    F = food-goal similarity (scikit-learn cosine_similarity)

Also supports KMeans persona clustering across community member vectors.
PRIVACY GUARANTEE: Sensitive allergies, intolerances, and medical notes are NEVER
included in matching feature vectors, cluster inputs, or public explanations.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score
from sklearn.metrics.pairwise import cosine_similarity

from ml.datasets.campus_data import SYNTHETIC_CIRCLES
from ml.recommendation.engine import normalize_diet

TASTE_VOCAB = [
    "high_protein",
    "balanced",
    "budget",
    "comfort",
    "spicy",
    "mild",
    "light",
    "fitness",
    "fiber_rich",
    "quick_bite",
    "vegan",
    "dairy_free",
    "low_carb",
    "gym_friendly",
    "group_favorite",
    "fest_special",
    "allergen_friendly",
]

CUISINE_VOCAB = ["North Indian", "South Indian", "Continental", "Asian"]

GOAL_VOCAB = [
    "balanced",
    "high_protein",
    "fitness",
    "budget_friendly",
    "plant_based",
    "energy",
    "discovery",
]

TIMING_VOCAB = ["breakfast", "lunch", "snack", "dinner"]


def _multi_hot(values: list[str] | None, vocab: list[str]) -> np.ndarray:
    lower_map = {v.lower(): idx for idx, v in enumerate(vocab)}
    vec = np.zeros(len(vocab), dtype=np.float64)
    for item in values or []:
        idx = lower_map.get(str(item).strip().lower())
        if idx is not None:
            vec[idx] = 1.0
    return vec


def _safe_cosine(vec_a: np.ndarray, vec_b: np.ndarray) -> float:
    norm_a = np.linalg.norm(vec_a)
    norm_b = np.linalg.norm(vec_b)
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return float(cosine_similarity(vec_a.reshape(1, -1), vec_b.reshape(1, -1))[0][0])


def _diet_compatibility(user_diet: str, target_diet: str) -> float:
    u = normalize_diet(user_diet)
    t = str(target_diet or "all").strip().lower()
    if t == "all":
        # Compatible with everyone, slightly higher affinity for flexible eaters
        return 0.85 if u in ("vegetarian", "eggetarian", "non_vegetarian") else 0.65
    t_norm = normalize_diet(t)
    if u == t_norm:
        return 1.0
    if u == "vegan" and t_norm == "vegetarian":
        return 0.65
    if u == "vegetarian" and t_norm == "vegan":
        return 0.80
    if u == "non_vegetarian" and t_norm in ("vegetarian", "vegan"):
        return 0.50
    if u in ("vegan", "vegetarian") and t_norm == "non_vegetarian":
        return 0.0
    return 0.45


def _budget_overlap(u_min: float, u_max: float, t_min: float, t_max: float) -> float:
    lo = max(u_min, t_min)
    hi = min(u_max, t_max)
    if hi >= lo:
        intersection = hi - lo
        union = max(u_max, t_max) - min(u_min, t_min)
        if union <= 0:
            return 1.0
        return float(np.clip(0.35 + 0.65 * (intersection / union), 0.0, 1.0))
    gap = lo - hi
    return float(np.clip(np.exp(-gap / 60.0) * 0.5, 0.0, 1.0))


@dataclass
class PublicMatchProfile:
    """Strictly non-sensitive public preferences used for Circle Match AI."""

    diet_type: str = "vegetarian"
    budget_min: float = 80.0
    budget_max: float = 160.0
    cuisines: list[str] = field(default_factory=list)
    taste_tags: list[str] = field(default_factory=list)
    food_goals: list[str] = field(default_factory=lambda: ["balanced"])
    meal_timings: list[str] = field(default_factory=lambda: ["lunch", "dinner"])
    campus: str = "Main Campus"
    allow_cross_college: bool = False

    def to_feature_vector(self) -> np.ndarray:
        """Convert ONLY non-sensitive preference attributes into a fixed ML vector."""
        diet_vec = _multi_hot([normalize_diet(self.diet_type)], ["vegan", "vegetarian", "eggetarian", "non_vegetarian"])
        cuisine_vec = _multi_hot(self.cuisines, CUISINE_VOCAB)
        taste_vec = _multi_hot(self.taste_tags, TASTE_VOCAB)
        goal_vec = _multi_hot(self.food_goals, GOAL_VOCAB)
        timing_vec = _multi_hot(self.meal_timings, TIMING_VOCAB)
        budget_mid = np.array(
            [np.clip((self.budget_min + self.budget_max) / 2.0 / 300.0, 0.0, 1.5)],
            dtype=np.float64,
        )
        return np.concatenate([diet_vec * 1.4, cuisine_vec, taste_vec, goal_vec * 1.2, timing_vec * 0.7, budget_mid])


class CircleMatchEngine:
    """Privacy-preserving weighted similarity & clustering engine for Circle Match AI."""

    def __init__(self, circles: list[dict[str, Any]] | None = None) -> None:
        self.circles: list[dict[str, Any]] = list(circles or SYNTHETIC_CIRCLES)

    def score_circle(self, profile: PublicMatchProfile, circle: dict[str, Any]) -> dict[str, Any]:
        """Compute M = 0.30*D + 0.25*T + 0.20*B + 0.15*C + 0.10*F."""
        d_score = _diet_compatibility(profile.diet_type, circle.get("diet_scope", "all"))
        if d_score == 0.0:
            # Respect hard dietary conflict
            return {
                "circle_id": circle["id"],
                "name": circle["name"],
                "description": circle.get("description", ""),
                "match_score": 0.0,
                "components": {"D": 0.0, "T": 0.0, "B": 0.0, "C": 0.0, "F": 0.0},
                "matching_reasons": ["Excluded due to dietary incompatibility"],
            }

        u_taste = _multi_hot(profile.taste_tags, TASTE_VOCAB)
        c_taste = _multi_hot(circle.get("taste_tags"), TASTE_VOCAB)
        t_score = _safe_cosine(u_taste, c_taste)

        b_score = _budget_overlap(
            profile.budget_min,
            profile.budget_max,
            float(circle.get("budget_min", 60.0)),
            float(circle.get("budget_max", 200.0)),
        )

        u_cuisine = _multi_hot(profile.cuisines, CUISINE_VOCAB)
        c_cuisine = _multi_hot(circle.get("cuisines"), CUISINE_VOCAB)
        c_score = _safe_cosine(u_cuisine, c_cuisine)

        u_goal = _multi_hot(profile.food_goals, GOAL_VOCAB)
        c_goal = _multi_hot(circle.get("food_goals"), GOAL_VOCAB)
        f_score = _safe_cosine(u_goal, c_goal)

        # Campus & timing alignment bonus folded cleanly into C/T bounds without exceeding [0, 1]
        match_score = 0.30 * d_score + 0.25 * t_score + 0.20 * b_score + 0.15 * c_score + 0.10 * f_score
        if profile.campus and circle.get("campus") and profile.campus.lower() == circle["campus"].lower():
            match_score = min(1.0, match_score + 0.08)

        reasons: list[str] = []
        if d_score >= 0.8:
            reasons.append(f"Strong dietary fit ({normalize_diet(profile.diet_type)})")
        if t_score >= 0.35:
            shared_tastes = sorted(
                {t.lower() for t in profile.taste_tags}
                & {t.lower() for t in (circle.get("taste_tags") or [])}
            )
            if shared_tastes:
                reasons.append(f"Shared food interests: {', '.join(shared_tastes)}")
        if b_score >= 0.65:
            reasons.append(
                f"Budget overlap (₹{circle.get('budget_min', 0):.0f}–₹{circle.get('budget_max', 0):.0f})"
            )
        if c_score >= 0.4:
            shared_cuisines = sorted(
                {c for c in profile.cuisines} & set(circle.get("cuisines") or [])
            )
            if shared_cuisines:
                reasons.append(f"Shared cuisines: {', '.join(shared_cuisines)}")
        if f_score >= 0.4:
            reasons.append("Aligned nutrition/food goals")

        return {
            "circle_id": circle["id"],
            "name": circle["name"],
            "description": circle.get("description", ""),
            "campus": circle.get("campus", ""),
            "is_cross_college": bool(circle.get("is_cross_college", False)),
            "diet_scope": circle.get("diet_scope", "all"),
            "budget_range_inr": [circle.get("budget_min", 60.0), circle.get("budget_max", 200.0)],
            "match_score": round(float(np.clip(match_score, 0.0, 1.0)), 4),
            "components": {
                "diet_D": round(d_score, 4),
                "taste_T": round(t_score, 4),
                "budget_B": round(b_score, 4),
                "cuisine_C": round(c_score, 4),
                "goal_F": round(f_score, 4),
            },
            "matching_reasons": reasons or ["General campus food discovery compatibility"],
        }

    def match_circles(self, profile: PublicMatchProfile, top_k: int = 5) -> dict[str, Any]:
        """Rank compatible food circles for a user without exposing private health data."""
        campus_lower = (profile.campus or "").strip().lower()
        if not profile.allow_cross_college:
            local_only = [c for c in self.circles if not c.get("is_cross_college", False)]
            if campus_lower:
                # Include user's dedicated campus circles + foundational Main Campus circles, isolating other colleges
                allowed_campuses = {campus_lower, "main campus", ""}
                scoped = [c for c in local_only if str(c.get("campus", "")).strip().lower() in allowed_campuses]
                candidate_circles = scoped or local_only
            else:
                candidate_circles = local_only
        else:
            candidate_circles = list(self.circles)

        scored = [self.score_circle(profile, c) for c in candidate_circles]
        eligible = [s for s in scored if s["match_score"] > 0.0]
        eligible.sort(key=lambda x: x["match_score"], reverse=True)
        top_circles = eligible[: max(1, top_k)]
        top_score = top_circles[0]["match_score"] if top_circles else 0.0
        reasons: list[str] = []
        for c in top_circles[:3]:
            reasons.extend(c["matching_reasons"])

        return {
            "recommended_circles": top_circles,
            "match_score": top_score,
            "matching_reasons": list(dict.fromkeys(reasons)),
            "privacy_notice": (
                "Matches are computed solely from explicitly shared food, cuisine, budget, "
                "and community preferences. Personal allergies and medical data are excluded."
            ),
            "scoring_formula": "M = 0.30*D + 0.25*T + 0.20*B + 0.15*C + 0.10*F",
        }

    @staticmethod
    def cluster_members(
        profiles: list[PublicMatchProfile],
        n_clusters: int = 4,
        random_state: int = 42,
    ) -> dict[str, Any]:
        """Cluster campus profiles into food-interest personas using scikit-learn KMeans."""
        if len(profiles) < 2:
            return {"cluster_labels": [0] * len(profiles), "silhouette_score": None, "n_clusters": len(profiles)}
        matrix = np.vstack([p.to_feature_vector() for p in profiles])
        k = max(2, min(n_clusters, len(profiles) - 1))
        km = KMeans(n_clusters=k, n_init=10, random_state=random_state)
        labels = km.fit_predict(matrix)
        sil = float(silhouette_score(matrix, labels)) if len(set(labels)) > 1 else 0.0
        return {
            "cluster_labels": labels.tolist(),
            "silhouette_score": round(sil, 4),
            "n_clusters": k,
        }

    def match_peers(
        self,
        target_user_id: str,
        target_profile: PublicMatchProfile,
        peer_candidates: list[dict[str, Any]],
        top_k: int = 5,
    ) -> dict[str, Any]:
        """
        Privacy-preserving peer-to-peer food interest matching using M = 0.30*D + 0.25*T + 0.20*B + 0.15*C + 0.10*F.
        `peer_candidates` only contains public fields (user_id, full_name, campus, public_bio, PublicMatchProfile).
        """
        scored_peers: list[dict[str, Any]] = []
        u_taste = _multi_hot(target_profile.taste_tags, TASTE_VOCAB)
        u_cuisine = _multi_hot(target_profile.cuisines, CUISINE_VOCAB)
        u_goal = _multi_hot(target_profile.food_goals, GOAL_VOCAB)

        for cand in peer_candidates:
            if cand["user_id"] == target_user_id:
                continue
            p: PublicMatchProfile = cand["profile"]
            d_score = _diet_compatibility(target_profile.diet_type, p.diet_type)
            if d_score == 0.0:
                continue

            t_score = _safe_cosine(u_taste, _multi_hot(p.taste_tags, TASTE_VOCAB))
            b_score = _budget_overlap(target_profile.budget_min, target_profile.budget_max, p.budget_min, p.budget_max)
            c_score = _safe_cosine(u_cuisine, _multi_hot(p.cuisines, CUISINE_VOCAB))
            f_score = _safe_cosine(u_goal, _multi_hot(p.food_goals, GOAL_VOCAB))

            score = 0.30 * d_score + 0.25 * t_score + 0.20 * b_score + 0.15 * c_score + 0.10 * f_score
            if target_profile.campus and p.campus and target_profile.campus.lower() == p.campus.lower():
                score = min(1.0, score + 0.03)

            scored_peers.append(
                {
                    "user_id": cand["user_id"],
                    "full_name": cand["full_name"],
                    "campus": cand["campus"],
                    "diet_type": normalize_diet(p.diet_type),
                    "preferred_cuisines": p.cuisines,
                    "budget_range_inr": [p.budget_min, p.budget_max],
                    "public_bio": cand.get("public_bio", ""),
                    "match_score": round(float(np.clip(score, 0.0, 1.0)), 4),
                }
            )

        scored_peers.sort(key=lambda x: x["match_score"], reverse=True)
        return {
            "recommended_peers": scored_peers[: max(1, top_k)],
            "privacy_notice": "Matched solely on opt-in public food/budget preferences; allergies never shared.",
        }
