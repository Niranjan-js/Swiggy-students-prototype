"""Strict Pydantic validation schemas for all API endpoints and structured LLM outputs."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

# ---------------------------------------------------------------------------
# Auth & User Profiles
# ---------------------------------------------------------------------------


class RegisterRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=255)
    full_name: str = Field(..., min_length=2, max_length=120)
    password: str = Field(..., min_length=8, max_length=128)
    campus: str = Field(default="Main Campus", min_length=2, max_length=120)
    # Self-registration is strictly scoped to student accounts; organizer/admin roles require admin promotion.
    role: Literal["student"] = "student"

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        cleaned = v.strip().lower()
        if "@" not in cleaned or "." not in cleaned.split("@")[-1]:
            raise ValueError("Invalid email format")
        return cleaned


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user_id: str
    role: str
    full_name: str


class AllergyItemSchema(BaseModel):
    ingredient: str = Field(..., min_length=2, max_length=80)
    severity: Literal["mild", "moderate", "severe"] = "severe"


class PreferencesUpdateRequest(BaseModel):
    diet_type: Literal["vegan", "vegetarian", "eggetarian", "non_vegetarian"] = "vegetarian"
    restrictions: list[str] = Field(default_factory=list)
    allergies: list[AllergyItemSchema] = Field(default_factory=list)
    budget_min: float = Field(default=80.0, ge=20.0, le=5000.0)
    budget_max: float = Field(default=160.0, ge=20.0, le=5000.0)
    preferred_cuisines: list[str] = Field(default_factory=list)
    taste_preferences: list[str] = Field(default_factory=list)
    meal_timings: list[Literal["breakfast", "lunch", "snack", "dinner"]] = Field(
        default_factory=lambda: ["lunch", "dinner"]
    )
    is_cross_college: bool = False
    declared_goals: list[str] = Field(default_factory=lambda: ["balanced"])
    primary_goal: Literal["balanced", "high_protein", "fitness", "light_meal", "energy", "budget_friendly"] = "balanced"
    protein_preference: Literal["standard", "moderate", "higher"] = "moderate"
    daily_calorie_target: int | None = Field(default=None, ge=800, le=5000)
    public_bio: str = Field(default="", max_length=300)
    allow_peer_matching: bool = True
    daily_budget_inr: float = Field(default=350.0, ge=80.0, le=5000.0)
    routine_mode: Literal["standard", "exam_week", "gym_day", "late_night", "mess_closed"] = "standard"
    hostel_or_pg: str = Field(default="Campus Hostel", max_length=120)
    meal_timing_profile: Literal["early_bird", "standard", "night_owl"] = "standard"
    allow_cross_college_circles: bool = False

    @field_validator("budget_max")
    @classmethod
    def check_budget_range(cls, v: float, info) -> float:
        bmin = info.data.get("budget_min", 0.0)
        if v < bmin:
            raise ValueError("budget_max must be >= budget_min")
        return v


class UserMeResponse(BaseModel):
    id: str
    email: str
    full_name: str
    role: str
    campus: str
    diet_type: str
    restrictions: list[str]
    allergies: list[AllergyItemSchema]
    budget_min: float
    budget_max: float
    preferred_cuisines: list[str]
    taste_preferences: list[str]
    meal_timings: list[str]
    declared_goals: list[str]
    primary_goal: str
    protein_preference: str
    daily_calorie_target: int | None
    public_bio: str
    allow_peer_matching: bool = True
    daily_budget_inr: float = 350.0
    routine_mode: str = "standard"
    hostel_or_pg: str = "Campus Hostel"
    meal_timing_profile: str = "standard"
    allow_cross_college_circles: bool = False
    healthy_streak_days: int = 1


# ---------------------------------------------------------------------------
# Nutrition AI
# ---------------------------------------------------------------------------


class NutritionRecommendRequest(BaseModel):
    budget_inr: float | None = Field(default=None, gt=0, le=5000)
    diet_type: Literal["vegan", "vegetarian", "eggetarian", "non_vegetarian"] | None = None
    allergies: list[str] | None = None
    goal: str | None = None
    protein_preference: Literal["standard", "moderate", "higher"] | None = None
    preferred_cuisines: list[str] | None = None
    taste_preferences: list[str] | None = None
    meal_timing: Literal["breakfast", "lunch", "snack", "dinner"] | None = None
    top_k: int = Field(default=5, ge=1, le=20)
    natural_query: str | None = Field(default=None, max_length=500)
    routine_mode: Literal["standard", "exam_week", "gym_day", "late_night", "mess_closed"] | None = None
    budget_mode: bool = False
    rank_by: Literal["score", "protein_per_rupee"] = "score"


class DishCompareRequest(BaseModel):
    item_ids: list[str] = Field(..., min_length=2, max_length=6)


class MealPlanRequest(BaseModel):
    daily_budget_inr: float = Field(default=320.0, ge=100.0, le=5000.0)


class MealFeedbackRequest(BaseModel):
    item_id: str = Field(..., min_length=2, max_length=64)
    event_type: Literal["view", "click", "cart_add", "ordered", "thumbs_up"]
    rating: float | None = Field(default=None, ge=1.0, le=5.0)


class RoleUpdateRequest(BaseModel):
    role: Literal["student", "organizer", "admin"]


class GroupOrderSplitRequest(BaseModel):
    item_ids: list[str] = Field(..., min_length=1, max_length=30)
    delivery_address: str = Field(..., min_length=5, max_length=280)


class MessageModerateRequest(BaseModel):
    moderation_status: Literal["approved", "flagged", "blocked"]


# ---------------------------------------------------------------------------
# Circles, Chat, and Polls
# ---------------------------------------------------------------------------


class CircleCreateRequest(BaseModel):
    name: str = Field(..., min_length=3, max_length=120)
    description: str = Field(default="", max_length=500)
    diet_scope: Literal["all", "vegan", "vegetarian", "eggetarian", "non_vegetarian"] = "all"
    cuisines: list[str] = Field(default_factory=list)
    taste_tags: list[str] = Field(default_factory=list)
    food_goals: list[str] = Field(default_factory=lambda: ["balanced"])
    budget_min: float = Field(default=60.0, ge=20.0, le=5000.0)
    budget_max: float = Field(default=200.0, ge=20.0, le=5000.0)
    meal_timings: list[Literal["breakfast", "lunch", "snack", "dinner"]] = Field(
        default_factory=lambda: ["lunch", "dinner"]
    )
    is_cross_college: bool = False


class MessageCreateRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=2000)


class PollCreateRequest(BaseModel):
    question: str = Field(..., min_length=4, max_length=280)
    options: list[str] = Field(..., min_length=2, max_length=8)
    allow_vote_change: bool = False


class PollVoteRequest(BaseModel):
    option_id: str = Field(..., min_length=1, max_length=64)


class PollSuggestRequest(BaseModel):
    meal_slot: Literal["breakfast", "lunch", "snack", "dinner"] = "lunch"
    budget_inr: float = Field(default=150.0, ge=50.0, le=1000.0)


# ---------------------------------------------------------------------------
# Group Orders
# ---------------------------------------------------------------------------


class GroupOrderCreateRequest(BaseModel):
    restaurant_id: str = Field(..., min_length=2, max_length=64)
    delivery_address: str = Field(..., min_length=5, max_length=280)
    circle_id: str | None = None
    invited_user_ids: list[str] = Field(default_factory=list)


class GroupOrderInviteRequest(BaseModel):
    user_id: str = Field(..., min_length=4, max_length=64)


class GroupOrderAddItemRequest(BaseModel):
    item_id: str = Field(..., min_length=2, max_length=64)
    quantity: int = Field(default=1, ge=1, le=20)


class GroupOrderConfirmRequest(BaseModel):
    explicit_confirmation: bool = Field(..., description="Must be explicitly true to authorize placement")
    offer_code: str | None = Field(default=None, max_length=64)
    idempotency_key: str = Field(..., min_length=8, max_length=128)


# ---------------------------------------------------------------------------
# CampusFest Events
# ---------------------------------------------------------------------------


class EventCreateRequest(BaseModel):
    title: str = Field(..., min_length=4, max_length=200)
    description: str = Field(default="", max_length=1000)
    location: str = Field(..., min_length=3, max_length=200)
    campus: str = Field(default="Main Campus", min_length=2, max_length=120)
    start_time: datetime
    end_time: datetime
    source_name: str = Field(..., min_length=3, max_length=160)
    food_stalls: list[dict[str, str]] = Field(default_factory=list)
    circle_id: str | None = None

    @field_validator("end_time")
    @classmethod
    def check_dates(cls, v: datetime, info) -> datetime:
        start = info.data.get("start_time")
        if start and v <= start:
            raise ValueError("end_time must be after start_time")
        return v


class EventVerifyRequest(BaseModel):
    verification_status: Literal["verified", "rejected"]


class PosterExtractRequest(BaseModel):
    poster_text: str = Field(..., min_length=10, max_length=3000)
    campus: str = Field(default="IIT North Campus", min_length=2, max_length=120)


# ---------------------------------------------------------------------------
# Demand Forecast & Swiggy MCP & AI Orchestrator
# ---------------------------------------------------------------------------


class ForecastRequest(BaseModel):
    day_of_week: int = Field(..., ge=0, le=6)
    hour: int = Field(default=13, ge=0, le=23)
    meal_slot: Literal["breakfast", "lunch", "snack", "dinner"] = "lunch"
    month: int = Field(default=12, ge=1, le=12)
    event_flag: bool = False
    festival_flag: bool = False
    exam_week_flag: bool = False
    mess_closed_flag: bool = False
    rain_flag: bool = False
    temperature_c: float = Field(default=26.0, ge=-5.0, le=50.0)
    poll_activity_by_category: dict[str, float] | None = None
    categories: list[str] | None = None


class SwiggySearchRequest(BaseModel):
    query: str = Field(default="", max_length=120)
    cuisine: str | None = Field(default=None, max_length=60)
    diet_type: Literal["vegan", "vegetarian", "eggetarian", "non_vegetarian"] | None = None
    max_price_inr: float | None = Field(default=None, gt=0, le=5000)
    restaurant_id: str | None = Field(default=None, max_length=64)


class OrchestratorChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=1500)
    context: dict[str, Any] = Field(default_factory=dict)


class RewardClaimRequest(BaseModel):
    activity: Literal[
        "poll_participation",
        "group_order_organized",
        "group_order_joined",
        "community_recommendation",
        "campus_event_participation",
        "balanced_streak_milestone",
    ]
    reference_id: str = Field(..., min_length=3, max_length=100)
    custom_reason: str | None = Field(default=None, max_length=240)


# ---------------------------------------------------------------------------
# Phase 1: Strict Structured LLM Output Schemas (extra="forbid")
# ---------------------------------------------------------------------------


class IntentEnum(StrEnum):
    nutrition_recommendation = "nutrition_recommendation"
    circle_matching = "circle_matching"
    social_community = "social_community"
    group_ordering = "group_ordering"
    campus_fest = "campus_fest"
    demand_forecast = "demand_forecast"
    rewards_lookup = "rewards_lookup"
    swiggy_commerce = "swiggy_commerce"
    general_help = "general_help"


class IntentRoute(BaseModel):
    model_config = ConfigDict(extra="forbid")

    intent: IntentEnum
    confidence: float = Field(default=0.8, ge=0.0, le=1.0)
    budget_inr: float | None = Field(default=None, gt=0.0, le=5000.0)
    goal: Literal["balanced", "high_protein", "fitness", "light_meal", "energy", "budget_friendly"] | None = None
    meal_timing: Literal["breakfast", "lunch", "snack", "dinner"] | None = None
    reason: str = Field(..., min_length=3, max_length=240)


class NutritionExplanationItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_id: str = Field(..., min_length=2, max_length=64)
    explanation: str = Field(..., min_length=5, max_length=280)


class NutritionExplanation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    headline: str = Field(..., min_length=5, max_length=200)
    item_explanations: list[NutritionExplanationItem] = Field(default_factory=list, max_length=5)
    safety_note: str = Field(default="Filtered deterministically against your saved dietary constraints.", max_length=240)


class CircleSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    headline: str = Field(..., min_length=5, max_length=200)
    key_themes: list[str] = Field(default_factory=list, max_length=5)
    leading_option: str | None = Field(default=None, max_length=160)
    recommended_next_step: str = Field(..., min_length=5, max_length=220)


class PollOptionDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(..., min_length=5, max_length=180)
    options: list[str] = Field(..., min_length=2, max_length=4)
    rationale: str = Field(..., min_length=5, max_length=200)


class PollSuggestions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    draft_requires_user_approval: Literal[True] = True
    suggestions: list[PollOptionDraft] = Field(..., min_length=1, max_length=3)


class EventStallExtracted(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=2, max_length=120)
    specialty: str = Field(default="Campus food stall", max_length=160)
    price_inr: str = Field(default="120", max_length=24)


class EventExtraction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=4, max_length=160)
    description: str = Field(default="", max_length=500)
    location: str = Field(..., min_length=2, max_length=140)
    source_name: str = Field(default="Student Poster Submission", max_length=120)
    food_stalls: list[EventStallExtracted] = Field(default_factory=list, max_length=12)
