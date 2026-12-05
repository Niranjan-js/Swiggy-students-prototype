"""
Relational database schema for Swiggy NutriCircle AI (Section 7).

Design principles:
- UUID primary keys across user/social/order/event/ledger entities.
- Foreign key constraints and indexes on frequent query paths.
- Sensitive allergies and nutrition profiles stored separately from public profile data.
- Immutable append-only reward ledger with unique idempotency keys.
- Audit log entries for orders, confirmations, auth, and security-sensitive actions.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.database.session import Base

JSON_VARIANT = JSON().with_variant(JSONB(), "postgresql")


def ensure_utc(dt: datetime | None) -> datetime | None:
    """Normalize naive SQLite datetimes to UTC so comparisons match PostgreSQL tz-aware datetimes."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _uuid_str() -> str:
    return str(uuid.uuid4())


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(32), default="student", index=True, nullable=False)
    campus: Mapped[str] = mapped_column(String(120), default="Main Campus", index=True, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    profile: Mapped[UserProfile | None] = relationship(back_populates="user", uselist=False, cascade="all, delete-orphan")
    dietary_preference: Mapped[DietaryPreference | None] = relationship(back_populates="user", uselist=False, cascade="all, delete-orphan")
    allergies: Mapped[list[Allergy]] = relationship(back_populates="user", cascade="all, delete-orphan")
    nutrition_profile: Mapped[NutritionProfile | None] = relationship(back_populates="user", uselist=False, cascade="all, delete-orphan")


Index("ix_users_email_lower", func.lower(User.email), unique=True)


class UserProfile(Base):
    """Non-sensitive public food preference profile."""

    __tablename__ = "user_profiles"

    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    budget_min: Mapped[float] = mapped_column(Float, default=80.0, nullable=False)
    budget_max: Mapped[float] = mapped_column(Float, default=160.0, nullable=False)
    preferred_cuisines: Mapped[list[str]] = mapped_column(JSON_VARIANT, default=list, nullable=False)
    taste_preferences: Mapped[list[str]] = mapped_column(JSON_VARIANT, default=list, nullable=False)
    meal_timings: Mapped[list[str]] = mapped_column(JSON_VARIANT, default=lambda: ["lunch", "dinner"], nullable=False)
    public_bio: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    allow_peer_matching: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"), nullable=False)
    daily_budget_inr: Mapped[float] = mapped_column(Float, default=350.0, nullable=False)
    routine_mode: Mapped[str] = mapped_column(String(32), default="standard", nullable=False)
    hostel_or_pg: Mapped[str] = mapped_column(String(120), default="Campus Hostel", nullable=False)
    meal_timing_profile: Mapped[str] = mapped_column(String(32), default="standard", nullable=False)
    allow_cross_college_circles: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"), nullable=False)
    healthy_streak_days: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    user: Mapped[User] = relationship(back_populates="profile")


class DietaryPreference(Base):
    __tablename__ = "dietary_preferences"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), unique=True, index=True, nullable=False)
    diet_type: Mapped[str] = mapped_column(String(32), default="vegetarian", index=True, nullable=False)
    restrictions: Mapped[list[str]] = mapped_column(JSON_VARIANT, default=list, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    user: Mapped[User] = relationship(back_populates="dietary_preference")


class Allergy(Base):
    """Private allergy/intolerance record (never exposed in public circle matching)."""

    __tablename__ = "allergies"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    ingredient: Mapped[str] = mapped_column(String(100), nullable=False)
    severity: Mapped[str] = mapped_column(String(32), default="severe", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    user: Mapped[User] = relationship(back_populates="allergies")


class NutritionProfile(Base):
    """Private user-declared nutrition goals."""

    __tablename__ = "nutrition_profiles"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), unique=True, index=True, nullable=False)
    declared_goals: Mapped[list[str]] = mapped_column(JSON_VARIANT, default=lambda: ["balanced"], nullable=False)
    primary_goal: Mapped[str] = mapped_column(String(64), default="balanced", nullable=False)
    protein_preference: Mapped[str] = mapped_column(String(32), default="moderate", nullable=False)
    daily_calorie_target: Mapped[int | None] = mapped_column(Integer, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    user: Mapped[User] = relationship(back_populates="nutrition_profile")


class FoodItem(Base):
    __tablename__ = "food_items"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(160), index=True, nullable=False)
    restaurant_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    restaurant_name: Mapped[str] = mapped_column(String(160), nullable=False)
    category: Mapped[str] = mapped_column(String(80), index=True, nullable=False)
    cuisine: Mapped[str] = mapped_column(String(80), index=True, nullable=False)
    diet_type: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    price_inr: Mapped[float] = mapped_column(Float, index=True, nullable=False)
    ingredients: Mapped[list[str] | None] = mapped_column(JSON_VARIANT, nullable=True)
    allergens: Mapped[list[str]] = mapped_column(JSON_VARIANT, default=list, nullable=False)
    cross_contact_risk: Mapped[list[str]] = mapped_column(JSON_VARIANT, default=list, nullable=False)
    ingredients_known: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"), nullable=False)
    tags: Mapped[list[str]] = mapped_column(JSON_VARIANT, default=list, nullable=False)
    meal_timings: Mapped[list[str]] = mapped_column(JSON_VARIANT, default=list, nullable=False)
    rating: Mapped[float] = mapped_column(Float, default=4.3, nullable=False)
    popularity_score: Mapped[float] = mapped_column(Float, default=0.8, nullable=False)
    is_available: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"), nullable=False)

    nutrition: Mapped[FoodNutrition | None] = relationship(back_populates="food_item", uselist=False, cascade="all, delete-orphan")


class FoodNutrition(Base):
    __tablename__ = "food_nutrition"

    item_id: Mapped[str] = mapped_column(String(64), ForeignKey("food_items.id", ondelete="CASCADE"), primary_key=True)
    calories: Mapped[int | None] = mapped_column(Integer, nullable=True)
    protein_g: Mapped[float | None] = mapped_column(Float, nullable=True)
    carbs_g: Mapped[float | None] = mapped_column(Float, nullable=True)
    fat_g: Mapped[float | None] = mapped_column(Float, nullable=True)
    fiber_g: Mapped[float | None] = mapped_column(Float, nullable=True)
    nutrition_source: Mapped[str] = mapped_column(String(32), default="verified_menu", nullable=False)

    food_item: Mapped[FoodItem] = relationship(back_populates="nutrition")


class Circle(Base):
    __tablename__ = "circles"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    name: Mapped[str] = mapped_column(String(120), unique=True, index=True, nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    diet_scope: Mapped[str] = mapped_column(String(32), default="all", nullable=False)
    cuisines: Mapped[list[str]] = mapped_column(JSON_VARIANT, default=list, nullable=False)
    taste_tags: Mapped[list[str]] = mapped_column(JSON_VARIANT, default=list, nullable=False)
    food_goals: Mapped[list[str]] = mapped_column(JSON_VARIANT, default=list, nullable=False)
    budget_min: Mapped[float] = mapped_column(Float, default=60.0, nullable=False)
    budget_max: Mapped[float] = mapped_column(Float, default=200.0, nullable=False)
    meal_timings: Mapped[list[str]] = mapped_column(JSON_VARIANT, default=lambda: ["lunch", "dinner"], nullable=False)
    campus: Mapped[str] = mapped_column(String(120), default="Main Campus", index=True, nullable=False)
    is_cross_college: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"), nullable=False)
    created_by: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class CircleMember(Base):
    __tablename__ = "circle_members"
    __table_args__ = (UniqueConstraint("circle_id", "user_id", name="uq_circle_member"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    circle_id: Mapped[str] = mapped_column(String(64), ForeignKey("circles.id", ondelete="CASCADE"), index=True, nullable=False)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    role: Mapped[str] = mapped_column(String(32), default="member", nullable=False)
    joined_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    circle_id: Mapped[str] = mapped_column(String(64), ForeignKey("circles.id", ondelete="CASCADE"), index=True, nullable=False)
    sender_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    sender_name: Mapped[str] = mapped_column(String(120), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    moderation_status: Mapped[str] = mapped_column(String(32), default="approved", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, index=True, nullable=False)


class Poll(Base):
    __tablename__ = "polls"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    circle_id: Mapped[str] = mapped_column(String(64), ForeignKey("circles.id", ondelete="CASCADE"), index=True, nullable=False)
    creator_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    question: Mapped[str] = mapped_column(String(280), nullable=False)
    options: Mapped[list[dict[str, str]]] = mapped_column(JSON_VARIANT, nullable=False)
    allow_vote_change: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"), nullable=False)
    is_closed: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class PollVote(Base):
    __tablename__ = "poll_votes"
    __table_args__ = (UniqueConstraint("poll_id", "user_id", name="uq_poll_user_vote"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    poll_id: Mapped[str] = mapped_column(String(36), ForeignKey("polls.id", ondelete="CASCADE"), index=True, nullable=False)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    option_id: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class GroupOrder(Base):
    __tablename__ = "group_orders"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    organizer_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    circle_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("circles.id", ondelete="SET NULL"), nullable=True)
    restaurant_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    restaurant_name: Mapped[str] = mapped_column(String(160), nullable=False)
    delivery_address: Mapped[str] = mapped_column(String(280), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="draft", index=True, nullable=False)
    applied_offer_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    subtotal_inr: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    fees_inr: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    discount_inr: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    final_total_inr: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), unique=True, nullable=True)
    external_order_ref: Mapped[str | None] = mapped_column(String(128), nullable=True)
    invite_code: Mapped[str | None] = mapped_column(String(32), unique=True, index=True, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    members: Mapped[list[GroupOrderMember]] = relationship(back_populates="order", cascade="all, delete-orphan")
    items: Mapped[list[GroupOrderItem]] = relationship(back_populates="order", cascade="all, delete-orphan")


class GroupOrderMember(Base):
    """Explicit authorization roster for who can contribute items to a group order."""

    __tablename__ = "group_order_members"
    __table_args__ = (UniqueConstraint("order_id", "user_id", name="uq_group_order_member"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    order_id: Mapped[str] = mapped_column(String(36), ForeignKey("group_orders.id", ondelete="CASCADE"), index=True, nullable=False)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    role: Mapped[str] = mapped_column(String(32), default="member", nullable=False)
    payment_ready: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"), nullable=False)
    payment_settled: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"), nullable=False)
    joined_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    order: Mapped[GroupOrder] = relationship(back_populates="members")


class GroupOrderItem(Base):
    __tablename__ = "group_order_items"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    order_id: Mapped[str] = mapped_column(String(36), ForeignKey("group_orders.id", ondelete="CASCADE"), index=True, nullable=False)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    item_id: Mapped[str] = mapped_column(String(64), ForeignKey("food_items.id", ondelete="RESTRICT"), nullable=False)
    item_name: Mapped[str] = mapped_column(String(160), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    unit_price_inr: Mapped[float] = mapped_column(Float, nullable=False)
    line_total_inr: Mapped[float] = mapped_column(Float, nullable=False)
    dietary_verified: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    order: Mapped[GroupOrder] = relationship(back_populates="items")


class Event(Base):
    __tablename__ = "events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    title: Mapped[str] = mapped_column(String(200), index=True, nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    location: Mapped[str] = mapped_column(String(200), nullable=False)
    campus: Mapped[str] = mapped_column(String(120), default="Main Campus", index=True, nullable=False)
    start_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True, nullable=False)
    end_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    organizer_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    source_name: Mapped[str] = mapped_column(String(160), nullable=False)
    verification_status: Mapped[str] = mapped_column(String(32), default="proposed", index=True, nullable=False)
    verified_by: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    food_stalls: Mapped[list[dict[str, str]]] = mapped_column(JSON_VARIANT, default=list, nullable=False)
    circle_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("circles.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class EventMember(Base):
    __tablename__ = "event_members"
    __table_args__ = (UniqueConstraint("event_id", "user_id", name="uq_event_member"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    event_id: Mapped[str] = mapped_column(String(36), ForeignKey("events.id", ondelete="CASCADE"), index=True, nullable=False)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    joined_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class RewardLedger(Base):
    """Immutable append-only reward transaction ledger with duplicate-claim prevention."""

    __tablename__ = "reward_ledger"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    points: Mapped[int] = mapped_column(Integer, nullable=False)
    activity: Mapped[str] = mapped_column(String(80), index=True, nullable=False)
    reason: Mapped[str] = mapped_column(String(280), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(160), unique=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, index=True, nullable=False)


class DemandHistory(Base):
    __tablename__ = "demand_history"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    date: Mapped[str] = mapped_column(String(16), index=True, nullable=False)
    hour: Mapped[int] = mapped_column(Integer, nullable=False)
    meal_slot: Mapped[str] = mapped_column(String(24), nullable=False)
    category: Mapped[str] = mapped_column(String(80), index=True, nullable=False)
    event_flag: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    festival_flag: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    order_count: Mapped[int] = mapped_column(Integer, nullable=False)
    data_origin: Mapped[str] = mapped_column(String(64), default="synthetic_campus_demand_v1", nullable=False)


class ForecastRecord(Base):
    __tablename__ = "forecasts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    forecast_period: Mapped[str] = mapped_column(String(120), index=True, nullable=False)
    category: Mapped[str] = mapped_column(String(80), index=True, nullable=False)
    predicted_orders: Mapped[int] = mapped_column(Integer, nullable=False)
    lower_80: Mapped[int] = mapped_column(Integer, nullable=False)
    upper_80: Mapped[int] = mapped_column(Integer, nullable=False)
    model_used: Mapped[str] = mapped_column(String(64), nullable=False)
    model_version: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class AuditLog(Base):
    """Immutable audit log for orders, payments, auth, and authorization checks."""

    __tablename__ = "audit_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    actor_user_id: Mapped[str | None] = mapped_column(String(36), index=True, nullable=True)
    action: Mapped[str] = mapped_column(String(100), index=True, nullable=False)
    resource_type: Mapped[str] = mapped_column(String(64), nullable=False)
    resource_id: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    details: Mapped[dict] = mapped_column(JSON_VARIANT, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, index=True, nullable=False)


class RevokedToken(Base):
    """Server-side JWT revocation list (logout / password change)."""

    __tablename__ = "revoked_tokens"

    jti: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    revoked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class UserMealFeedback(Base):
    """Logged implicit/explicit meal interaction feedback for future ranker calibration."""

    __tablename__ = "user_meal_feedback"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    item_id: Mapped[str] = mapped_column(String(64), ForeignKey("food_items.id", ondelete="CASCADE"), index=True, nullable=False)
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)  # view | click | cart_add | ordered | thumbs_up
    rating: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, index=True, nullable=False)

