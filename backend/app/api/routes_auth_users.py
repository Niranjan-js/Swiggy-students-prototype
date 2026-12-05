"""Authentication, token revocation/refresh, and User Profile / Privacy API routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from backend.app.database.session import get_db
from backend.app.models.entities import (
    Allergy,
    AuditLog,
    DietaryPreference,
    NutritionProfile,
    User,
    UserProfile,
)
from backend.app.schemas.contracts import (
    AllergyItemSchema,
    LoginRequest,
    PreferencesUpdateRequest,
    RegisterRequest,
    TokenResponse,
    UserMeResponse,
)
from backend.app.security.auth import (
    create_access_token,
    get_current_user,
    get_current_user_with_token,
    hash_password,
    revoke_token_payload,
    verify_password,
)
from backend.app.security.guards import SlidingWindowRateLimiter, sanitize_text

router = APIRouter(tags=["auth", "users"])
auth_rate_limiter = SlidingWindowRateLimiter(max_requests=40, window_seconds=60, namespace="auth")


def _client_key(request: Request, suffix: str) -> str:
    host = request.client.host if request.client else "unknown"
    return f"{host}:{suffix}"


@router.post("/auth/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, request: Request, db: Session = Depends(get_db)):
    if not auth_rate_limiter.allow(_client_key(request, "register")):
        raise HTTPException(status_code=429, detail="Too many registration attempts; try again shortly")

    normalized_email = payload.email.strip().lower()
    existing = db.scalar(select(User).where(func.lower(User.email) == normalized_email))
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email is already registered")

    # Public signup strictly creates 'student' accounts; organizer/admin roles require admin promotion.
    user = User(
        email=normalized_email,
        full_name=sanitize_text(payload.full_name, max_length=120),
        password_hash=hash_password(payload.password),
        role="student",
        campus=sanitize_text(payload.campus, max_length=120),
    )
    db.add(user)
    db.flush()

    db.add(UserProfile(user_id=user.id))
    db.add(DietaryPreference(user_id=user.id, diet_type="vegetarian", restrictions=[]))
    db.add(NutritionProfile(user_id=user.id, declared_goals=["balanced"], primary_goal="balanced"))
    db.add(
        AuditLog(
            actor_user_id=user.id,
            action="user_registered",
            resource_type="user",
            resource_id=user.id,
            status="success",
            details={"role": user.role, "campus": user.campus},
        )
    )
    db.commit()
    db.refresh(user)

    token = create_access_token(
        user.id,
        user.role,
        email=user.email,
        full_name=user.full_name,
        campus=user.campus,
    )
    return TokenResponse(access_token=token, user_id=user.id, role=user.role, full_name=user.full_name)


@router.post("/auth/login", response_model=TokenResponse)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    if not auth_rate_limiter.allow(_client_key(request, "login")):
        raise HTTPException(status_code=429, detail="Too many login attempts; try again shortly")

    email = payload.email.strip().lower()
    user = db.scalar(select(User).where(func.lower(User.email) == email))
    if user is None or not verify_password(payload.password, user.password_hash):
        db.add(
            AuditLog(
                actor_user_id=user.id if user else None,
                action="login_failed",
                resource_type="user",
                resource_id=email,
                status="failed",
                details={},
            )
        )
        db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")

    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is deactivated")

    token = create_access_token(
        user.id,
        user.role,
        email=user.email,
        full_name=user.full_name,
        campus=user.campus,
    )
    return TokenResponse(access_token=token, user_id=user.id, role=user.role, full_name=user.full_name)


@router.post("/auth/logout")
def logout(
    auth_ctx: tuple[User, dict] = Depends(get_current_user_with_token),
    db: Session = Depends(get_db),
):
    user, payload = auth_ctx
    revoke_token_payload(payload, db)
    db.add(
        AuditLog(
            actor_user_id=user.id,
            action="user_logout",
            resource_type="user",
            resource_id=user.id,
            status="success",
            details={},
        )
    )
    db.commit()
    return {"logged_out": True}


@router.post("/auth/refresh", response_model=TokenResponse)
def refresh_token(
    auth_ctx: tuple[User, dict] = Depends(get_current_user_with_token),
    db: Session = Depends(get_db),
):
    user, payload = auth_ctx
    revoke_token_payload(payload, db)
    new_token = create_access_token(
        user.id,
        user.role,
        email=user.email,
        full_name=user.full_name,
        campus=user.campus,
    )
    return TokenResponse(access_token=new_token, user_id=user.id, role=user.role, full_name=user.full_name)


def _serialize_user_me(db: Session, user: User) -> UserMeResponse:
    profile = db.get(UserProfile, user.id)
    diet = db.scalar(select(DietaryPreference).where(DietaryPreference.user_id == user.id))
    nut = db.scalar(select(NutritionProfile).where(NutritionProfile.user_id == user.id))
    allergies = db.scalars(select(Allergy).where(Allergy.user_id == user.id)).all()
    return UserMeResponse(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        campus=user.campus,
        diet_type=diet.diet_type if diet else "vegetarian",
        restrictions=list(diet.restrictions) if diet else [],
        allergies=[AllergyItemSchema(ingredient=a.ingredient, severity=a.severity) for a in allergies],
        budget_min=profile.budget_min if profile else 80.0,
        budget_max=profile.budget_max if profile else 160.0,
        preferred_cuisines=list(profile.preferred_cuisines) if profile else [],
        taste_preferences=list(profile.taste_preferences) if profile else [],
        meal_timings=list(profile.meal_timings) if profile else ["lunch", "dinner"],
        declared_goals=list(nut.declared_goals) if nut else ["balanced"],
        primary_goal=nut.primary_goal if nut else "balanced",
        protein_preference=nut.protein_preference if nut else "moderate",
        daily_calorie_target=nut.daily_calorie_target if nut else None,
        public_bio=profile.public_bio if profile else "",
        allow_peer_matching=bool(profile.allow_peer_matching) if profile else True,
        daily_budget_inr=float(profile.daily_budget_inr) if profile else 350.0,
        routine_mode=profile.routine_mode if profile else "standard",
        hostel_or_pg=profile.hostel_or_pg if profile else "Campus Hostel",
        meal_timing_profile=profile.meal_timing_profile if profile else "standard",
        allow_cross_college_circles=bool(profile.allow_cross_college_circles) if profile else False,
        healthy_streak_days=int(profile.healthy_streak_days) if profile else 1,
    )


@router.get("/users/me", response_model=UserMeResponse)
def get_me(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _serialize_user_me(db, current_user)


@router.put("/users/preferences", response_model=UserMeResponse)
def update_preferences(
    payload: PreferencesUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    profile = db.get(UserProfile, current_user.id)
    if profile is None:
        profile = UserProfile(user_id=current_user.id)
        db.add(profile)
    profile.budget_min = payload.budget_min
    profile.budget_max = payload.budget_max
    profile.preferred_cuisines = [sanitize_text(c, 60) for c in payload.preferred_cuisines]
    profile.taste_preferences = [sanitize_text(t, 60) for t in payload.taste_preferences]
    profile.meal_timings = list(payload.meal_timings)
    profile.public_bio = sanitize_text(payload.public_bio, 300)
    profile.allow_peer_matching = payload.allow_peer_matching
    profile.daily_budget_inr = payload.daily_budget_inr
    profile.routine_mode = payload.routine_mode
    profile.hostel_or_pg = sanitize_text(payload.hostel_or_pg, 120) or "Campus Hostel"
    profile.meal_timing_profile = payload.meal_timing_profile
    profile.allow_cross_college_circles = payload.allow_cross_college_circles

    diet = db.scalar(select(DietaryPreference).where(DietaryPreference.user_id == current_user.id))
    if diet is None:
        diet = DietaryPreference(user_id=current_user.id)
        db.add(diet)
    diet.diet_type = payload.diet_type
    diet.restrictions = [sanitize_text(r, 80).lower() for r in payload.restrictions]

    nut = db.scalar(select(NutritionProfile).where(NutritionProfile.user_id == current_user.id))
    if nut is None:
        nut = NutritionProfile(user_id=current_user.id)
        db.add(nut)
    nut.declared_goals = list(payload.declared_goals)
    nut.primary_goal = payload.primary_goal
    nut.protein_preference = payload.protein_preference
    nut.daily_calorie_target = payload.daily_calorie_target

    db.execute(delete(Allergy).where(Allergy.user_id == current_user.id))
    seen_ingredients: set[str] = set()
    for al in payload.allergies:
        ing = sanitize_text(al.ingredient, 80).lower()
        if ing and ing not in seen_ingredients:
            seen_ingredients.add(ing)
            db.add(Allergy(user_id=current_user.id, ingredient=ing, severity=al.severity))

    db.commit()
    return _serialize_user_me(db, current_user)


@router.get("/users/me/export")
def export_my_data(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Privacy data portability export for the authenticated user only."""
    return {
        "profile": _serialize_user_me(db, current_user).model_dump(),
        "privacy_notice": "Export generated exclusively for account owner.",
    }


@router.delete("/users/me")
def delete_my_account(
    auth_ctx: tuple[User, dict] = Depends(get_current_user_with_token),
    db: Session = Depends(get_db),
):
    """Permanently delete user profile, allergies, preferences, and revoke current token."""
    user, payload = auth_ctx
    revoke_token_payload(payload, db)
    db.delete(user)
    db.commit()
    return {"deleted": True}


@router.get("/users/directory")
def campus_directory(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Privacy-safe campus member directory for inviting friends to group orders (never exposes allergies or emails)."""
    users = db.scalars(
        select(User)
        .where(User.is_active.is_(True), User.campus == current_user.campus, User.id != current_user.id)
        .order_by(User.created_at.desc())
        .limit(50)
    ).all()
    return {
        "members": [{"user_id": u.id, "full_name": u.full_name, "campus": u.campus, "role": u.role} for u in users]
    }
