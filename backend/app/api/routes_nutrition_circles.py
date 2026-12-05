"""Nutrition AI, Circle Match AI, Social Chat, Polls, and WebSocket routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.agents.llm_client import AIQuotaExceededError
from backend.app.agents.matching_agent import CircleMatchAgent
from backend.app.agents.nutrition_agent import NutritionAgent
from backend.app.agents.reward_agent import RewardAgent
from backend.app.agents.social_agent import SocialAgent
from backend.app.database.session import SessionLocal, get_db
from backend.app.models.entities import (
    Circle,
    CircleMember,
    FoodItem,
    Message,
    Poll,
    User,
    UserMealFeedback,
    UserProfile,
)
from backend.app.schemas.contracts import (
    CircleCreateRequest,
    DishCompareRequest,
    MealFeedbackRequest,
    MealPlanRequest,
    MessageCreateRequest,
    NutritionRecommendRequest,
    PollCreateRequest,
    PollSuggestRequest,
    PollVoteRequest,
)
from backend.app.security.auth import authenticate_ws_token, get_current_user
from backend.app.security.guards import SlidingWindowRateLimiter, sanitize_text
from backend.app.services.ws_manager import ws_manager

router = APIRouter(tags=["nutrition", "circles", "social"])

_nutrition_agent = NutritionAgent()
_matching_agent = CircleMatchAgent()
_social_agent = SocialAgent()
_reward_agent = RewardAgent()

ai_rate_limiter = SlidingWindowRateLimiter(max_requests=60, window_seconds=60, namespace="ai")
ws_rate_limiter = SlidingWindowRateLimiter(max_requests=40, window_seconds=60, namespace="ws")


@router.post("/nutrition/recommend")
def recommend_food(
    payload: NutritionRecommendRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not ai_rate_limiter.allow(f"nut:{current_user.id}"):
        raise HTTPException(status_code=429, detail="Rate limit exceeded for nutrition recommendations")
    overrides = payload.model_dump(exclude_none=True)
    try:
        return _nutrition_agent.recommend_for_user(db, current_user, overrides=overrides)
    except AIQuotaExceededError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc


@router.post("/nutrition/compare")
def compare_dishes(
    payload: DishCompareRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _nutrition_agent.compare_dishes(db, payload.item_ids)


@router.post("/nutrition/meal-plan")
def daily_meal_plan(
    payload: MealPlanRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _nutrition_agent.build_daily_meal_plan(db, current_user, daily_budget_inr=payload.daily_budget_inr)


@router.post("/nutrition/feedback", status_code=status.HTTP_201_CREATED)
def log_meal_feedback(
    payload: MealFeedbackRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    item = db.get(FoodItem, payload.item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Food item not found")
    fb = UserMealFeedback(
        user_id=current_user.id,
        item_id=payload.item_id,
        event_type=payload.event_type,
        rating=payload.rating,
    )
    db.add(fb)
    streak_days = None
    if payload.event_type in ("ordered", "thumbs_up"):
        prof = db.get(UserProfile, current_user.id)
        if prof is not None:
            prof.healthy_streak_days = int(getattr(prof, "healthy_streak_days", 1) or 1) + 1
            streak_days = prof.healthy_streak_days
    db.commit()
    return {
        "recorded": True,
        "id": fb.id,
        "item_id": payload.item_id,
        "event_type": payload.event_type,
        "healthy_streak_days": streak_days,
    }


@router.get("/circles")
def discover_circles(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    matched = _matching_agent.recommend_circles(db, current_user, top_k=10)
    joined_ids = set(
        db.scalars(select(CircleMember.circle_id).where(CircleMember.user_id == current_user.id)).all()
    )
    for rec in matched["recommended_circles"]:
        rec["is_joined"] = rec["circle_id"] in joined_ids
    return matched


@router.get("/circles/peers")
def discover_compatible_peers(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _matching_agent.recommend_peers(db, current_user, top_k=5)


@router.post("/circles", status_code=status.HTTP_201_CREATED)
def create_circle(
    payload: CircleCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    safe_name = sanitize_text(payload.name, 120)
    existing = db.scalar(select(Circle).where(Circle.name == safe_name))
    if existing is not None:
        raise HTTPException(status_code=409, detail=f"Circle '{safe_name}' already exists")

    circle = Circle(
        name=safe_name,
        description=sanitize_text(payload.description, 500),
        diet_scope=payload.diet_scope,
        cuisines=[sanitize_text(c, 60) for c in payload.cuisines],
        taste_tags=[sanitize_text(t, 60) for t in payload.taste_tags],
        food_goals=[sanitize_text(g, 60) for g in payload.food_goals],
        budget_min=payload.budget_min,
        budget_max=payload.budget_max,
        meal_timings=list(payload.meal_timings),
        campus=current_user.campus,
        is_cross_college=payload.is_cross_college,
        created_by=current_user.id,
    )
    db.add(circle)
    db.flush()
    db.add(CircleMember(circle_id=circle.id, user_id=current_user.id, role="moderator"))
    db.commit()
    db.refresh(circle)
    return {
        "id": circle.id,
        "name": circle.name,
        "description": circle.description,
        "diet_scope": circle.diet_scope,
        "campus": circle.campus,
        "is_cross_college": bool(circle.is_cross_college),
    }


@router.post("/circles/{circle_id}/join")
def join_circle(
    circle_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    circle = db.get(Circle, circle_id)
    if circle is None:
        raise HTTPException(status_code=404, detail="Circle not found")

    existing = db.scalar(
        select(CircleMember).where(CircleMember.circle_id == circle_id, CircleMember.user_id == current_user.id)
    )
    if existing is None:
        db.add(CircleMember(circle_id=circle_id, user_id=current_user.id, role="member"))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
    return {"circle_id": circle.id, "circle_name": circle.name, "joined": True}


@router.get("/circles/{circle_id}/messages")
def read_messages(
    circle_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    circle = db.get(Circle, circle_id)
    if circle is None:
        raise HTTPException(status_code=404, detail="Circle not found")

    is_member = db.scalar(
        select(CircleMember).where(CircleMember.circle_id == circle_id, CircleMember.user_id == current_user.id)
    )
    if not is_member:
        raise HTTPException(status_code=403, detail="Join the circle before reading circle messages")

    msgs = db.scalars(
        select(Message)
        .where(Message.circle_id == circle_id, Message.moderation_status != "blocked")
        .order_by(Message.created_at.asc())
    ).all()
    return {
        "circle_id": circle_id,
        "messages": [
            {
                "id": m.id,
                "sender_id": m.sender_id,
                "sender_name": m.sender_name,
                "content": m.content,
                "moderation_status": m.moderation_status,
                "created_at": m.created_at.isoformat(),
            }
            for m in msgs
        ],
    }


@router.post("/circles/{circle_id}/messages", status_code=status.HTTP_201_CREATED)
async def post_message(
    circle_id: str,
    payload: MessageCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    circle = db.get(Circle, circle_id)
    if circle is None:
        raise HTTPException(status_code=404, detail="Circle not found")

    msg_data = _social_agent.post_message(db, circle_id, current_user, payload.content)
    await ws_manager.broadcast(circle_id, {"type": "chat_message", "data": msg_data})
    return msg_data


@router.get("/circles/{circle_id}/summary")
def summarize_circle(
    circle_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    circle = db.get(Circle, circle_id)
    if circle is None:
        raise HTTPException(status_code=404, detail="Circle not found")
    try:
        return _social_agent.summarize_circle(db, circle_id, current_user)
    except AIQuotaExceededError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc


@router.post("/circles/{circle_id}/suggest-polls")
def suggest_circle_polls(
    circle_id: str,
    payload: PollSuggestRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    circle = db.get(Circle, circle_id)
    if circle is None:
        raise HTTPException(status_code=404, detail="Circle not found")
    try:
        return _social_agent.suggest_polls(
            db, circle_id, current_user, meal_slot=payload.meal_slot, budget_inr=payload.budget_inr
        )
    except AIQuotaExceededError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc


@router.post("/circles/{circle_id}/polls", status_code=status.HTTP_201_CREATED)
async def create_poll(
    circle_id: str,
    payload: PollCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    circle = db.get(Circle, circle_id)
    if circle is None:
        raise HTTPException(status_code=404, detail="Circle not found")

    poll_data = _social_agent.create_poll(
        db,
        circle_id,
        current_user,
        payload.question,
        payload.options,
        allow_vote_change=payload.allow_vote_change,
    )
    await ws_manager.broadcast(circle_id, {"type": "poll_created", "data": poll_data})
    return poll_data


@router.get("/circles/{circle_id}/polls")
def list_circle_polls(
    circle_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    circle = db.get(Circle, circle_id)
    if circle is None:
        raise HTTPException(status_code=404, detail="Circle not found")
    is_member = db.scalar(
        select(CircleMember).where(CircleMember.circle_id == circle_id, CircleMember.user_id == current_user.id)
    )
    if not is_member:
        raise HTTPException(status_code=403, detail="Join the circle before viewing polls")

    polls = db.scalars(select(Poll).where(Poll.circle_id == circle_id).order_by(Poll.created_at.desc())).all()
    return {"circle_id": circle_id, "polls": [_social_agent.get_poll_summary(db, p) for p in polls]}


@router.post("/polls/{poll_id}/vote")
async def vote_poll(
    poll_id: str,
    payload: PollVoteRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    poll_summary = _social_agent.cast_vote(db, poll_id, current_user, payload.option_id)
    awarded = None
    try:
        awarded = _reward_agent.award_points(
            db,
            user=current_user,
            activity="poll_participation",
            reference_id=poll_id,
        )
    except HTTPException:
        pass
    poll_summary["reward_awarded"] = awarded
    await ws_manager.broadcast(poll_summary["circle_id"], {"type": "poll_updated", "data": poll_summary})
    return poll_summary


@router.post("/polls/{poll_id}/close")
async def close_poll(
    poll_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    summary = _social_agent.close_poll(db, poll_id, current_user)
    await ws_manager.broadcast(summary["circle_id"], {"type": "poll_closed", "data": summary})
    return summary


@router.websocket("/ws/circles/{circle_id}")
async def circle_websocket(websocket: WebSocket, circle_id: str, token: str | None = None):
    """Authenticated WebSocket channel for real-time circle chat, polls, and group order cheers."""
    db = SessionLocal()
    try:
        user = authenticate_ws_token(token, db)
        if user is None:
            await websocket.close(code=4401)
            return
        is_member = db.scalar(
            select(CircleMember).where(CircleMember.circle_id == circle_id, CircleMember.user_id == user.id)
        )
        if not is_member:
            await websocket.close(code=4403)
            return
    finally:
        db.close()

    await ws_manager.connect(circle_id, websocket)
    try:
        await websocket.send_json({"type": "connected", "circle_id": circle_id, "user_id": user.id})
        while True:
            incoming = await websocket.receive_json()
            if not ws_rate_limiter.allow(f"{user.id}:{circle_id}"):
                await websocket.send_json({"type": "error", "detail": "WebSocket message rate limit exceeded"})
                continue
            text = str(incoming.get("content", "")).strip()
            if not text:
                continue
            db_msg = SessionLocal()
            try:
                user_obj = db_msg.get(User, user.id)
                if user_obj is not None:
                    saved = _social_agent.post_message(db_msg, circle_id, user_obj, text)
                    await ws_manager.broadcast(circle_id, {"type": "chat_message", "data": saved})
            except HTTPException as exc:
                await websocket.send_json({"type": "error", "detail": exc.detail})
            finally:
                db_msg.close()
    except WebSocketDisconnect:
        ws_manager.disconnect(circle_id, websocket)
