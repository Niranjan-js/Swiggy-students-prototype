"""Circle Match AI Agent (privacy-preserving food community & peer matching)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.agents.llm_client import load_agent_prompt
from backend.app.models.entities import Circle, DietaryPreference, NutritionProfile, User, UserProfile
from ml.matching.engine import CircleMatchEngine, PublicMatchProfile


class CircleMatchAgent:
    """Agent 3: Privacy-preserving community and opt-in peer compatibility matching."""

    def __init__(self) -> None:
        self.system_prompt = load_agent_prompt("matching.txt")

    @staticmethod
    def _build_public_profile(db: Session, user: User) -> PublicMatchProfile:
        profile = db.get(UserProfile, user.id)
        diet_pref = db.scalar(select(DietaryPreference).where(DietaryPreference.user_id == user.id))
        nut_prof = db.scalar(select(NutritionProfile).where(NutritionProfile.user_id == user.id))
        # Strictly exclude private allergies & medical details
        return PublicMatchProfile(
            diet_type=diet_pref.diet_type if diet_pref else "vegetarian",
            budget_min=profile.budget_min if profile else 80.0,
            budget_max=profile.budget_max if profile else 160.0,
            cuisines=list(profile.preferred_cuisines) if profile else [],
            taste_tags=list(profile.taste_preferences) if profile else [],
            food_goals=list(nut_prof.declared_goals) if nut_prof else ["balanced"],
            meal_timings=list(profile.meal_timings) if profile else ["lunch", "dinner"],
            campus=user.campus,
            allow_cross_college=bool(profile.allow_cross_college_circles) if profile else False,
        )

    def recommend_circles(self, db: Session, user: User, top_k: int = 5) -> dict[str, Any]:
        public_profile = self._build_public_profile(db, user)
        user_prof = db.get(UserProfile, user.id)
        allow_cross = bool(user_prof.allow_cross_college_circles) if user_prof else False
        stmt = select(Circle) if allow_cross else select(Circle).where(Circle.is_cross_college.is_(False))
        db_circles = db.scalars(stmt).all()
        circle_dicts = [
            {
                "id": c.id,
                "name": c.name,
                "description": c.description,
                "diet_scope": c.diet_scope,
                "cuisines": c.cuisines,
                "taste_tags": c.taste_tags,
                "food_goals": c.food_goals,
                "budget_min": c.budget_min,
                "budget_max": c.budget_max,
                "meal_timings": c.meal_timings,
                "campus": c.campus,
                "is_cross_college": bool(c.is_cross_college),
            }
            for c in db_circles
        ]

        engine = CircleMatchEngine(circle_dicts)
        result = engine.match_circles(public_profile, top_k=top_k)
        return {"agent": "CircleMatchAgent", **result}

    def recommend_peers(self, db: Session, user: User, top_k: int = 5) -> dict[str, Any]:
        target_profile = self._build_public_profile(db, user)
        rows = db.execute(
            select(User, UserProfile, DietaryPreference, NutritionProfile)
            .join(UserProfile, User.id == UserProfile.user_id)
            .outerjoin(DietaryPreference, User.id == DietaryPreference.user_id)
            .outerjoin(NutritionProfile, User.id == NutritionProfile.user_id)
            .where(User.is_active.is_(True), UserProfile.allow_peer_matching.is_(True), User.id != user.id)
        ).all()

        candidates: list[dict[str, Any]] = []
        for peer_user, peer_prof, peer_diet, peer_nut in rows:
            candidates.append(
                {
                    "user_id": peer_user.id,
                    "full_name": peer_user.full_name,
                    "campus": peer_user.campus,
                    "public_bio": peer_prof.public_bio,
                    "profile": PublicMatchProfile(
                        diet_type=peer_diet.diet_type if peer_diet else "vegetarian",
                        budget_min=peer_prof.budget_min,
                        budget_max=peer_prof.budget_max,
                        cuisines=list(peer_prof.preferred_cuisines),
                        taste_tags=list(peer_prof.taste_preferences),
                        food_goals=list(peer_nut.declared_goals) if peer_nut else ["balanced"],
                        meal_timings=list(peer_prof.meal_timings),
                        campus=peer_user.campus,
                    ),
                }
            )

        engine = CircleMatchEngine()
        res = engine.match_peers(user.id, target_profile, candidates, top_k=top_k)
        return {"agent": "CircleMatchAgent", **res}
