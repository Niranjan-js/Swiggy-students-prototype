"""Group Ordering, CampusFest, Demand Forecasting, Rewards, Swiggy MCP, and Orchestrator routes."""

from __future__ import annotations

import json
from datetime import UTC
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.agents.campusfest_agent import CampusFestAgent
from backend.app.agents.forecasting_agent import DemandForecastAgent
from backend.app.agents.group_order_agent import GroupOrderAgent
from backend.app.agents.llm_client import AIQuotaExceededError
from backend.app.agents.orchestrator import NutriCircleOrchestrator
from backend.app.agents.reward_agent import RewardAgent
from backend.app.agents.swiggy_agent import SwiggyIntegrationAgent
from backend.app.database.session import get_db
from backend.app.models.entities import Event, EventMember, GroupOrder, GroupOrderMember, RewardLedger, User
from backend.app.schemas.contracts import (
    EventCreateRequest,
    EventVerifyRequest,
    ForecastRequest,
    GroupOrderAddItemRequest,
    GroupOrderConfirmRequest,
    GroupOrderCreateRequest,
    GroupOrderInviteRequest,
    GroupOrderSplitRequest,
    OrchestratorChatRequest,
    PosterExtractRequest,
    RewardClaimRequest,
    SwiggySearchRequest,
)
from backend.app.security.auth import get_current_user
from backend.app.security.guards import SlidingWindowRateLimiter
from backend.app.services.ws_manager import ws_manager

router = APIRouter(tags=["group-orders", "events", "rewards", "forecast", "swiggy", "ai"])

_group_agent = GroupOrderAgent()
_campus_agent = CampusFestAgent()
_forecast_agent = DemandForecastAgent()
_reward_agent = RewardAgent()
_swiggy_agent = SwiggyIntegrationAgent()
_orchestrator = NutriCircleOrchestrator()

ai_orch_limiter = SlidingWindowRateLimiter(max_requests=50, window_seconds=60, namespace="ai_orch")
EVAL_REPORT_PATH = Path(__file__).resolve().parents[3] / "ml" / "artifacts" / "evaluation_report.json"
LLM_EVAL_REPORT_PATH = Path(__file__).resolve().parents[3] / "ml" / "artifacts" / "llm_eval_report.json"


class ReadyToggleRequest(BaseModel):
    ready: bool = True


class SettleToggleRequest(BaseModel):
    settled: bool = True


# ---------------------------------------------------------------------------
# Group Orders
# ---------------------------------------------------------------------------

@router.get("/group-orders")
def list_my_group_orders(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    member_order_ids = db.scalars(
        select(GroupOrderMember.order_id).where(GroupOrderMember.user_id == current_user.id)
    ).all()
    orders = db.scalars(
        select(GroupOrder)
        .where((GroupOrder.organizer_id == current_user.id) | (GroupOrder.id.in_(member_order_ids or [""])))
        .order_by(GroupOrder.created_at.desc())
    ).all()
    return {"group_orders": [_group_agent.summarize_order(db, o) for o in orders]}


@router.post("/group-orders", status_code=status.HTTP_201_CREATED)
def create_group_order(
    payload: GroupOrderCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _group_agent.create_group_order(
        db,
        organizer=current_user,
        restaurant_id=payload.restaurant_id,
        delivery_address=payload.delivery_address,
        circle_id=payload.circle_id,
        invited_user_ids=payload.invited_user_ids,
    )


@router.post("/group-orders/split-compatible")
def split_compatible_group_orders(
    payload: GroupOrderSplitRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _group_agent.split_compatible_orders(
        db,
        organizer=current_user,
        item_ids=payload.item_ids,
        delivery_address=payload.delivery_address,
    )


@router.get("/group-orders/{order_id}")
def get_group_order(
    order_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    order = db.get(GroupOrder, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Group order not found")
    membership = db.scalar(
        select(GroupOrderMember).where(GroupOrderMember.order_id == order_id, GroupOrderMember.user_id == current_user.id)
    )
    if membership is None and order.organizer_id != current_user.id and current_user.role != "admin":
        raise HTTPException(status_code=403, detail="Access denied: not a member of this group order")
    return _group_agent.summarize_order(db, order)


@router.post("/group-orders/{order_id}/invite")
def invite_to_group_order(
    order_id: str,
    payload: GroupOrderInviteRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _group_agent.invite_member(db, order_id=order_id, actor=current_user, target_user_id=payload.user_id)


@router.post("/group-orders/{order_id}/items")
def add_group_order_item(
    order_id: str,
    payload: GroupOrderAddItemRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _group_agent.add_item(
        db,
        order_id=order_id,
        user=current_user,
        item_id=payload.item_id,
        quantity=payload.quantity,
    )


@router.delete("/group-orders/{order_id}/items/{item_row_id}")
def remove_group_order_item(
    order_id: str,
    item_row_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _group_agent.remove_item(db, order_id=order_id, item_row_id=item_row_id, actor=current_user)


@router.post("/group-orders/{order_id}/ready")
def toggle_member_payment_ready(
    order_id: str,
    payload: ReadyToggleRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _group_agent.mark_member_ready(db, order_id=order_id, user=current_user, ready=payload.ready)


@router.post("/group-orders/{order_id}/settle")
def toggle_member_payment_settled(
    order_id: str,
    payload: SettleToggleRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _group_agent.set_payment_settled(db, order_id=order_id, user=current_user, settled=payload.settled)


@router.post("/group-orders/join/{invite_code}")
def join_group_order_by_invite_code(
    invite_code: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _group_agent.join_by_invite_code(db, invite_code=invite_code, user=current_user)


@router.post("/group-orders/{order_id}/cancel")
def cancel_group_order(
    order_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _group_agent.cancel_order(db, order_id=order_id, actor=current_user)


@router.post("/group-orders/{order_id}/confirm")
async def confirm_group_order(
    order_id: str,
    payload: GroupOrderConfirmRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    summary = _group_agent.confirm_order(
        db,
        order_id=order_id,
        actor=current_user,
        explicit_confirmation=payload.explicit_confirmation,
        idempotency_key=payload.idempotency_key,
        offer_code=payload.offer_code,
    )
    reward_res = None
    try:
        reward_res = _reward_agent.award_points(
            db,
            user=current_user,
            activity="group_order_organized",
            reference_id=order_id,
        )
    except HTTPException:
        pass
    summary["reward_awarded"] = reward_res

    order_row = db.get(GroupOrder, order_id)
    if order_row and order_row.circle_id:
        await ws_manager.broadcast(
            order_row.circle_id,
            {
                "type": "group_order_confirmed",
                "data": summary.get("celebration") or {"headline": f"Order confirmed at {summary['restaurant']}!"},
            },
        )
    return summary


# ---------------------------------------------------------------------------
# CampusFest Events
# ---------------------------------------------------------------------------

@router.get("/events")
def list_events(
    include_proposed: bool = Query(default=True),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stmt = select(Event).order_by(Event.start_time.asc())
    if not include_proposed:
        stmt = stmt.where(Event.verification_status == "verified")
    events = db.scalars(stmt).all()
    results = []
    for ev in events:
        count = len(db.scalars(select(EventMember).where(EventMember.event_id == ev.id)).all())
        results.append(CampusFestAgent.serialize_event(ev, attendee_count=count))
    return {"events": results}


@router.post("/events", status_code=status.HTTP_201_CREATED)
def create_event(
    payload: EventCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _campus_agent.create_event(
        db,
        creator=current_user,
        title=payload.title,
        description=payload.description,
        location=payload.location,
        campus=payload.campus,
        start_time=payload.start_time,
        end_time=payload.end_time,
        source_name=payload.source_name,
        food_stalls=payload.food_stalls,
        circle_id=payload.circle_id,
    )


@router.post("/events/{event_id}/verify")
def verify_event(
    event_id: str,
    payload: EventVerifyRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _campus_agent.verify_event(
        db, event_id=event_id, actor=current_user, status_value=payload.verification_status
    )


@router.post("/events/{event_id}/join")
def join_event(
    event_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    res = _campus_agent.join_event(db, event_id=event_id, user=current_user)
    if res["is_verified"]:
        try:
            _reward_agent.award_points(
                db,
                user=current_user,
                activity="campus_event_participation",
                reference_id=event_id,
            )
        except HTTPException:
            pass
    return res


@router.get("/events/{event_id}/intelligence")
def event_intelligence(
    event_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _campus_agent.get_event_intelligence(db, event_id=event_id, user=current_user)


@router.post("/events/extract-poster")
def extract_event_poster(
    payload: PosterExtractRequest,
    current_user: User = Depends(get_current_user),
):
    try:
        return _campus_agent.extract_event_from_poster(
            poster_text=payload.poster_text,
            user=current_user,
            campus=payload.campus,
        )
    except AIQuotaExceededError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Rewards
# ---------------------------------------------------------------------------

@router.get("/rewards/me")
def get_my_rewards(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _reward_agent.get_user_rewards(db, current_user)


@router.post("/rewards/claim", status_code=status.HTTP_201_CREATED)
def claim_reward(
    payload: RewardClaimRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _reward_agent.award_points(
        db,
        user=current_user,
        activity=payload.activity,
        reference_id=payload.reference_id,
    )


@router.get("/rewards/leaderboard")
def rewards_leaderboard(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.execute(
        select(
            User.id,
            User.full_name,
            User.campus,
            func.coalesce(func.sum(RewardLedger.points), 0).label("total_points"),
        )
        .outerjoin(RewardLedger, User.id == RewardLedger.user_id)
        .group_by(User.id, User.full_name, User.campus)
        .order_by(func.coalesce(func.sum(RewardLedger.points), 0).desc())
        .limit(15)
    ).all()
    return {
        "leaderboard": [
            {
                "rank": idx + 1,
                "user_id": r.id,
                "full_name": r.full_name,
                "campus": r.campus,
                "total_points": int(r.total_points),
            }
            for idx, r in enumerate(rows)
        ]
    }


# ---------------------------------------------------------------------------
# Demand Forecasting & Swiggy MCP & AI Orchestrator & ML Metrics
# ---------------------------------------------------------------------------

@router.get("/rewards/campus-leaderboard")
def rewards_campus_leaderboard(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return {"campus_leaderboard": _reward_agent.get_campus_leaderboard(db)}


@router.post("/forecast/demand")
def forecast_demand(
    payload: ForecastRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not ai_orch_limiter.allow(f"fc:{current_user.id}"):
        raise HTTPException(status_code=429, detail="Rate limit exceeded for demand forecasting")
    return _forecast_agent.forecast(db, payload.model_dump())


@router.post("/swiggy/search")
def swiggy_search(
    payload: SwiggySearchRequest,
    current_user: User = Depends(get_current_user),
):
    return _swiggy_agent.search_restaurants(
        query=payload.query,
        cuisine=payload.cuisine,
        diet_type=payload.diet_type,
        max_price_inr=payload.max_price_inr,
        restaurant_id=payload.restaurant_id,
    )


@router.get("/swiggy/orders/{order_id}")
def track_swiggy_order(
    order_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    local_order = db.get(GroupOrder, order_id) or db.scalar(
        select(GroupOrder).where(GroupOrder.external_order_ref == order_id)
    )
    if local_order is not None:
        membership = db.scalar(
            select(GroupOrderMember).where(
                GroupOrderMember.order_id == local_order.id, GroupOrderMember.user_id == current_user.id
            )
        )
        if membership is None and local_order.organizer_id != current_user.id and current_user.role != "admin":
            raise HTTPException(status_code=403, detail="Access denied: not authorized to track this order")
        if local_order.status != "confirmed":
            raise HTTPException(status_code=400, detail=f"Order '{local_order.id}' has not been confirmed/placed yet")
        return {
            "order_id": local_order.id,
            "external_order_ref": local_order.external_order_ref,
            "status": local_order.status,
            "restaurant": local_order.restaurant_name,
            "final_total_inr": local_order.final_total_inr,
            "tracking_stages": [
                {"stage": "order_confirmed", "completed": True},
                {"stage": "preparing_at_kitchen", "completed": False},
                {"stage": "out_for_delivery", "completed": False},
            ],
        }
    return _swiggy_agent.track_order(order_id)


@router.post("/ai/orchestrate")
def orchestrate_ai(
    payload: OrchestratorChatRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not ai_orch_limiter.allow(f"orch:{current_user.id}"):
        raise HTTPException(status_code=429, detail="Rate limit exceeded for AI orchestrator")
    try:
        return _orchestrator.route(db, current_user, payload.message, context=payload.context)
    except AIQuotaExceededError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc


@router.get("/ml/evaluation")
def get_ml_evaluation(current_user: User = Depends(get_current_user)):
    if not EVAL_REPORT_PATH.exists():
        raise HTTPException(status_code=404, detail="Evaluation report not generated yet")
    report = json.loads(EVAL_REPORT_PATH.read_text(encoding="utf-8"))
    if LLM_EVAL_REPORT_PATH.exists():
        report["llm_evaluation"] = json.loads(LLM_EVAL_REPORT_PATH.read_text(encoding="utf-8"))
    return report


class PersonaSwitchRequest(BaseModel):
    email: str


@router.get("/demo/personas")
def list_demo_personas():
    """Return all synthetic campus demo personas (blocked in production)."""
    from backend.app.config import get_settings
    from ml.datasets.campus_data import DEMO_PERSONAS

    if get_settings().app_env.lower() == "production":
        raise HTTPException(status_code=403, detail="Demo endpoints are disabled in production")
    return {"personas": DEMO_PERSONAS, "is_synthetic": True, "data_origin": "synthetic_campus_catalog_v2"}


@router.post("/demo/switch-persona")
def switch_demo_persona(payload: PersonaSwitchRequest, db: Session = Depends(get_db)):
    """Switch active demo user among seeded synthetic personas without manual password entry."""
    from backend.app.config import get_settings
    from backend.app.security.auth import create_access_token

    if get_settings().app_env.lower() == "production":
        raise HTTPException(status_code=403, detail="Demo endpoints are disabled in production")
    user = db.scalar(select(User).where(func.lower(User.email) == payload.email.strip().lower()))
    if user is None:
        bootstrap_dev_demo(db)
        user = db.scalar(select(User).where(func.lower(User.email) == payload.email.strip().lower()))
    if user is None:
        raise HTTPException(status_code=404, detail="Requested demo persona not found")
    token = create_access_token(user.id, user.role)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user_id": user.id,
        "email": user.email,
        "role": user.role,
        "campus": user.campus,
        "full_name": user.full_name,
        "is_synthetic": True,
    }


@router.post("/demo/reset")
def reset_dev_demo(db: Session = Depends(get_db)):
    """Guarded demo reset (explicitly blocked with 403 in production)."""
    from backend.app.config import get_settings

    env = get_settings().app_env.lower()
    if env == "production" or env not in {"development", "demo", "test"}:
        raise HTTPException(status_code=403, detail="Demo reset is restricted to development/demo/test environments")
    result = bootstrap_dev_demo(db)
    return {"reset_mode": env, **result}


@router.post("/demo/bootstrap")
def bootstrap_dev_demo(db: Session = Depends(get_db)):
    """
    Development-only one-click demo initializer (disabled in production).
    Seeds all synthetic campus personas, verified + proposed CampusFest events,
    sample campus circles, polls, and an active Veggie Circle group order.
    """
    from datetime import datetime, timedelta

    from backend.app.config import get_settings
    from backend.app.models.entities import (
        Allergy,
        CircleMember,
        DietaryPreference,
        FoodItem,
        GroupOrderItem,
        Message,
        NutritionProfile,
        Poll,
        PollVote,
        UserProfile,
    )
    from backend.app.security.auth import create_access_token, hash_password
    from ml.datasets.campus_data import DEMO_PERSONAS, SYNTHETIC_CIRCLES, SYNTHETIC_EVENTS

    settings = get_settings()
    if settings.app_env.lower() == "production":
        raise HTTPException(status_code=403, detail="Demo bootstrap is disabled in production")

    def _ensure_persona(p: dict) -> User:
        email = str(p["email"]).strip().lower()
        u = db.scalar(select(User).where(func.lower(User.email) == email))
        if u is None:
            u = User(
                email=email,
                full_name=p["full_name"],
                password_hash=hash_password("DemoPass!2026"),
                role=p.get("role", "student"),
                campus=p.get("campus", "IIT North Campus"),
            )
            db.add(u)
            db.flush()
            db.add(
                UserProfile(
                    user_id=u.id,
                    budget_min=max(60.0, round(float(p.get("budget_max", 150.0)) * 0.55, 0)),
                    budget_max=float(p.get("budget_max", 150.0)),
                    daily_budget_inr=float(p.get("daily_budget_inr", 350.0)),
                    routine_mode=p.get("routine_mode", "standard"),
                    hostel_or_pg=p.get("hostel_or_pg"),
                    preferred_cuisines=["North Indian", "South Indian"],
                    taste_preferences=["high_protein", "balanced"],
                    meal_timings=["breakfast", "lunch", "dinner"],
                    allow_cross_college_circles=bool(p.get("allow_cross_college_circles", False)),
                    public_bio=f"{p.get('campus', 'Campus')} member ({p.get('hostel_or_pg', 'Hostel')}).",
                )
            )
            db.add(DietaryPreference(user_id=u.id, diet_type=p.get("diet_type", "vegetarian"), restrictions=[]))
            db.add(
                NutritionProfile(
                    user_id=u.id,
                    declared_goals=[p.get("primary_goal", "balanced"), "high_protein"],
                    primary_goal=p.get("primary_goal", "balanced"),
                    protein_preference=p.get("protein_preference", "higher"),
                    daily_calorie_target=2000,
                )
            )
            for al in p.get("allergies", []):
                db.add(Allergy(user_id=u.id, ingredient=al, severity="severe"))
        return u

    seeded_users: dict[str, User] = {}
    for persona in DEMO_PERSONAS:
        seeded_users[str(persona["email"]).lower()] = _ensure_persona(persona)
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

    # Link campus students to matching campus circles
    campus_circle_defaults = {
        "IIT South Campus": "circle_iits_meals",
        "NIT Innovation Hub": "circle_nit_coders",
        "BITS Hostel Quad": "circle_fitness",
        "DTU Student Enclave": "circle_dtu_shakes",
    }
    for u in seeded_users.values():
        default_cid = campus_circle_defaults.get(u.campus)
        if default_cid and default_cid in existing_circles and not db.scalar(
            select(CircleMember).where(CircleMember.circle_id == default_cid, CircleMember.user_id == u.id)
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
            _group_agent._recompute_totals(db, draft_go, offer_code="CAMPUSGROUP10")

    try:
        _reward_agent.award_points(db, user=arun, activity="balanced_streak_milestone", reference_id="demo-init")
    except HTTPException:
        pass

    db.commit()
    token = create_access_token(arun.id, arun.role)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user_id": arun.id,
        "role": arun.role,
        "full_name": arun.full_name,
        "demo_password": "DemoPass!2026",
    }
