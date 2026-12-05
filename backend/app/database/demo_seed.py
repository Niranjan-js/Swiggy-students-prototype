"""Deterministic, idempotent demo dataset seeding shared across startup and demo bootstrap."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from functools import lru_cache

from argon2 import PasswordHasher
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.models.entities import (
    Allergy,
    CircleMember,
    DietaryPreference,
    Event,
    EventMember,
    FoodItem,
    GroupOrder,
    GroupOrderItem,
    GroupOrderMember,
    Message,
    NutritionProfile,
    Poll,
    PollVote,
    User,
    UserProfile,
)
from ml.datasets.campus_data import DEMO_PERSONAS, SYNTHETIC_CIRCLES, SYNTHETIC_EVENTS

DEMO_USER_PASSWORD = "DemoPass!2026"
_demo_hasher = PasswordHasher()


@lru_cache(maxsize=1)
def get_demo_password_hash() -> str:
    """Compute and cache the Argon2id hash for the demo password once per process."""
    return _demo_hasher.hash(DEMO_USER_PASSWORD)


def deterministic_demo_user_id(email: str) -> str:
    """Derive a stable UUID string per demo email so serverless instances agree on user IDs."""
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, f"swiggy-nutricircle-demo:{email.strip().lower()}"))


def ensure_persona_user(db: Session, persona: dict) -> User:
    """Ensure a single demo persona user and their profile/allergy rows exist idempotently."""
    email = str(persona["email"]).strip().lower()
    user = db.scalar(select(User).where(func.lower(User.email) == email))
    if user is None:
        user = User(
            id=deterministic_demo_user_id(email),
            email=email,
            full_name=persona["full_name"],
            password_hash=get_demo_password_hash(),
            role=persona.get("role", "student"),
            campus=persona.get("campus", "IIT North Campus"),
        )
        db.add(user)
        db.flush()
        db.add(
            UserProfile(
                user_id=user.id,
                budget_min=max(60.0, round(float(persona.get("budget_max", 150.0)) * 0.55, 0)),
                budget_max=float(persona.get("budget_max", 150.0)),
                daily_budget_inr=float(persona.get("daily_budget_inr", 350.0)),
                routine_mode=persona.get("routine_mode", "standard"),
                hostel_or_pg=persona.get("hostel_or_pg") or "Campus Hostel",
                preferred_cuisines=["North Indian", "South Indian"],
                taste_preferences=["high_protein", "balanced"],
                meal_timings=["breakfast", "lunch", "dinner"],
                allow_cross_college_circles=bool(persona.get("allow_cross_college_circles", False)),
                public_bio=f"{persona.get('campus', 'Campus')} member ({persona.get('hostel_or_pg', 'Hostel')}).",
            )
        )
        db.add(DietaryPreference(user_id=user.id, diet_type=persona.get("diet_type", "vegetarian"), restrictions=[]))
        db.add(
            NutritionProfile(
                user_id=user.id,
                declared_goals=[persona.get("primary_goal", "balanced"), "high_protein"],
                primary_goal=persona.get("primary_goal", "balanced"),
                protein_preference=persona.get("protein_preference", "higher"),
                daily_calorie_target=2000,
            )
        )
        for allergy_ing in persona.get("allergies", []):
            db.add(Allergy(user_id=user.id, ingredient=allergy_ing, severity="severe"))
    return user


def ensure_demo_seeded(db: Session) -> User:
    """
    Idempotently seed all demo personas, circles memberships, chat messages,
    lunch polls, CampusFest events, and starter group order. Returns Arun User.
    """
    from backend.app.agents.group_order_agent import GroupOrderAgent
    from backend.app.agents.reward_agent import RewardAgent

    try:
        seeded_users: dict[str, User] = {}
        for persona in DEMO_PERSONAS:
            seeded_users[str(persona["email"]).lower()] = ensure_persona_user(db, persona)
        db.flush()

        arun = seeded_users["arun@campus.edu"]
        priya = seeded_users["priya@campus.edu"]
        rohan = seeded_users["rohan@campus.edu"]
        council = seeded_users["council@campus.edu"]

        existing_circles = {c["id"] for c in SYNTHETIC_CIRCLES}
        for u in (arun, priya, rohan):
            for cid in ("circle_veggie", "circle_budget"):
                if cid in existing_circles and not db.scalar(
                    select(CircleMember).where(CircleMember.circle_id == cid, CircleMember.user_id == u.id)
                ):
                    db.add(CircleMember(circle_id=cid, user_id=u.id, role="member"))

        campus_circle_defaults = {
            "IIT South Campus": "circle_iits_meals",
            "NIT Innovation Hub": "circle_nit_coders",
            "BITS Hostel Quad": "circle_fitness",
            "DTU Student Enclave": "circle_dtu_shakes",
        }
        for u in seeded_users.values():
            default_cid = campus_circle_defaults.get(u.campus)
            if (
                default_cid
                and default_cid in existing_circles
                and not db.scalar(
                    select(CircleMember).where(CircleMember.circle_id == default_cid, CircleMember.user_id == u.id)
                )
            ):
                db.add(CircleMember(circle_id=default_cid, user_id=u.id, role="member"))

        if not db.scalar(select(Message).where(Message.circle_id == "circle_veggie")):
            db.add(
                Message(
                    circle_id="circle_veggie",
                    sender_id=priya.id,
                    sender_name=priya.full_name,
                    content="GreenBowl Campus Kitchen has High-Protein Paneer Rice Bowls (₹135, 24g protein) ready for lunch!",
                    moderation_status="approved",
                )
            )
            db.add(
                Message(
                    circle_id="circle_veggie",
                    sender_id=rohan.id,
                    sender_name=rohan.full_name,
                    content="If our group hits ₹500+, apply CAMPUSGROUP10 for 10% off together!",
                    moderation_status="approved",
                )
            )

        poll = db.scalar(select(Poll).where(Poll.circle_id == "circle_veggie"))
        if poll is None:
            poll = Poll(
                circle_id="circle_veggie",
                creator_id=priya.id,
                question="Today's Veggie Circle Lunch Poll",
                options=[
                    {"id": "opt_1", "label": "High-Protein Paneer Rice Bowl"},
                    {"id": "opt_2", "label": "Classic Hyderabadi Veg Biryani"},
                    {"id": "opt_3", "label": "Balanced Mini Veg Thali"},
                ],
                allow_vote_change=False,
            )
            db.add(poll)
            db.flush()
            db.add(PollVote(poll_id=poll.id, user_id=priya.id, option_id="opt_1"))
            db.add(PollVote(poll_id=poll.id, user_id=rohan.id, option_id="opt_2"))

        now = datetime.now(UTC)
        for idx, ev_def in enumerate(SYNTHETIC_EVENTS):
            ev = db.scalar(select(Event).where(Event.title == ev_def["title"]))
            if ev is None:
                is_verified = ev_def.get("verification_status") == "verified"
                ev = Event(
                    title=ev_def["title"],
                    description=ev_def["description"],
                    location=ev_def["location"],
                    campus=ev_def["campus"],
                    start_time=now + timedelta(days=1 + idx),
                    end_time=now + timedelta(days=3 + idx),
                    organizer_id=council.id if is_verified else rohan.id,
                    source_name=ev_def["source_name"],
                    verification_status=ev_def.get("verification_status", "proposed"),
                    verified_by=council.id if is_verified else None,
                    food_stalls=ev_def.get("food_stalls", []),
                    circle_id=ev_def.get("circle_id"),
                )
                db.add(ev)
                db.flush()
                if idx == 0:
                    db.add(EventMember(event_id=ev.id, user_id=arun.id))
                    db.add(EventMember(event_id=ev.id, user_id=priya.id))

        draft_go = db.scalar(select(GroupOrder).where(GroupOrder.organizer_id == arun.id, GroupOrder.status == "draft"))
        if draft_go is None:
            draft_go = GroupOrder(
                organizer_id=arun.id,
                circle_id="circle_veggie",
                restaurant_id="rest_greenbowl",
                restaurant_name="GreenBowl Campus Kitchen",
                delivery_address="North Hostel Gate, IIT North Campus",
                status="draft",
            )
            db.add(draft_go)
            db.flush()
            db.add(GroupOrderMember(order_id=draft_go.id, user_id=arun.id, role="organizer", payment_ready=True))
            db.add(GroupOrderMember(order_id=draft_go.id, user_id=priya.id, role="member", payment_ready=True))
            db.add(GroupOrderMember(order_id=draft_go.id, user_id=rohan.id, role="member", payment_ready=False))

            paneer = db.get(FoodItem, "item_paneer_rice")
            soya = db.get(FoodItem, "item_vegan_soya_pulao")
            if paneer and soya:
                db.add(
                    GroupOrderItem(
                        order_id=draft_go.id,
                        user_id=arun.id,
                        item_id=paneer.id,
                        item_name=paneer.name,
                        quantity=2,
                        unit_price_inr=paneer.price_inr,
                        line_total_inr=round(paneer.price_inr * 2, 2),
                        dietary_verified=True,
                    )
                )
                db.add(
                    GroupOrderItem(
                        order_id=draft_go.id,
                        user_id=priya.id,
                        item_id=soya.id,
                        item_name=soya.name,
                        quantity=2,
                        unit_price_inr=soya.price_inr,
                        line_total_inr=round(soya.price_inr * 2, 2),
                        dietary_verified=True,
                    )
                )
                db.flush()
                GroupOrderAgent()._recompute_totals(db, draft_go, offer_code="CAMPUSGROUP10")

        try:
            RewardAgent().award_points(db, user=arun, activity="balanced_streak_milestone", reference_id="demo-init")
        except HTTPException:
            pass

        db.commit()
        return arun
    except IntegrityError:
        # Handle rare concurrent cold-start initialization against shared SQLite/Postgres cleanly.
        db.rollback()
        arun = db.scalar(select(User).where(func.lower(User.email) == "arun@campus.edu"))
        if arun is None:
            raise
        return arun
