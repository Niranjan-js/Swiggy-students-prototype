"""Reward AI Agent backed by immutable append-only ledger & duplicate-claim guard."""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.agents.llm_client import load_agent_prompt
from backend.app.models.entities import RewardLedger, User

# Platform-defined ethical engagement policy (never rewards restrictive eating/calorie deprivation)
REWARD_POLICY: dict[str, tuple[int, str]] = {
    "poll_participation": (10, "Participated in a community meal poll"),
    "group_order_organized": (35, "Coordinated a campus group meal order"),
    "group_order_joined": (15, "Joined a community group meal order"),
    "community_recommendation": (15, "Shared helpful meal feedback with circle"),
    "campus_event_participation": (25, "Engaged in a verified CampusFest food community"),
    "balanced_streak_milestone": (40, "Completed balanced community meal habit milestone"),
}


class RewardAgent:
    """Agent 8: Auditable immutable reward ledger without unhealthy restriction incentives."""

    def __init__(self) -> None:
        self.system_prompt = load_agent_prompt("rewards.txt")

    def award_points(
        self,
        db: Session,
        *,
        user: User,
        activity: str,
        reference_id: str,
        custom_reason: str | None = None,
    ) -> dict[str, Any]:
        policy = REWARD_POLICY.get(activity)
        if policy is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unsupported or disallowed reward activity '{activity}'",
            )

        points, default_reason = policy
        idempotency_key = f"{user.id}:{activity}:{reference_id}"

        existing = db.scalar(select(RewardLedger).where(RewardLedger.idempotency_key == idempotency_key))
        if existing is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Duplicate reward claim rejected for activity '{activity}' and reference '{reference_id}'",
            )

        entry = RewardLedger(
            user_id=user.id,
            points=points,
            activity=activity,
            reason=custom_reason or default_reason,
            idempotency_key=idempotency_key,
        )
        db.add(entry)
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Duplicate reward claim rejected",
            ) from exc

        db.refresh(entry)
        return {
            "agent": "RewardAgent",
            "user_id": user.id,
            "points_earned": entry.points,
            "activity": entry.activity,
            "reason": entry.reason,
            "ledger_reference": entry.id,
            "created_at": entry.created_at.isoformat(),
        }

    @staticmethod
    def get_user_rewards(db: Session, user: User) -> dict[str, Any]:
        total_points = db.scalar(
            select(func.coalesce(func.sum(RewardLedger.points), 0)).where(RewardLedger.user_id == user.id)
        )
        ledger = db.scalars(
            select(RewardLedger)
            .where(RewardLedger.user_id == user.id)
            .order_by(RewardLedger.created_at.desc())
        ).all()
        return {
            "user_id": user.id,
            "total_points": int(total_points or 0),
            "tier": (
                "Campus Gold"
                if (total_points or 0) >= 200
                else ("Circle Supporter" if (total_points or 0) >= 75 else "Explorer")
            ),
            "ledger": [
                {
                    "ledger_reference": row.id,
                    "points": row.points,
                    "activity": row.activity,
                    "reason": row.reason,
                    "created_at": row.created_at.isoformat(),
                }
                for row in ledger
            ],
            "policy_notice": "Points reward positive social & balanced participation only; never calorie restriction.",
        }

    @staticmethod
    def get_campus_leaderboard(db: Session) -> list[dict[str, Any]]:
        """Aggregate auditable RewardLedger totals and active student counts across campuses."""
        from backend.app.models.entities import UserProfile

        rows = db.execute(
            select(
                User.campus,
                func.count(func.distinct(User.id)).label("student_count"),
                func.coalesce(func.sum(RewardLedger.points), 0).label("total_points"),
            )
            .outerjoin(RewardLedger, User.id == RewardLedger.user_id)
            .group_by(User.campus)
            .order_by(func.coalesce(func.sum(RewardLedger.points), 0).desc())
            .limit(15)
        ).all()

        streaks_by_campus: dict[str, list[int]] = {}
        for u_campus, streak in db.execute(
            select(User.campus, UserProfile.healthy_streak_days).join(UserProfile, User.id == UserProfile.user_id)
        ).all():
            streaks_by_campus.setdefault(u_campus, []).append(int(streak or 1))

        return [
            {
                "rank": idx + 1,
                "campus": r.campus,
                "student_count": int(r.student_count),
                "total_points": int(r.total_points or 0),
                "avg_healthy_streak": round(
                    sum(streaks_by_campus.get(r.campus, [1])) / max(1, len(streaks_by_campus.get(r.campus, [1]))), 1
                ),
            }
            for idx, r in enumerate(rows)
        ]
