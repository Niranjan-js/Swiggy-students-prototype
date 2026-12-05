"""JWT authentication with JTI revocation, Argon2 password hashing, and RBAC."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from backend.app.config import get_settings
from backend.app.database.session import get_db
from backend.app.models.entities import RevokedToken, User
from backend.app.services.cache_pubsub import shared_cache_store

_password_hasher = PasswordHasher()
_bearer_scheme = HTTPBearer(auto_error=False)


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _password_hasher.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify plaintext password against stored Argon2 hash."""
    try:
        return _password_hasher.verify(password_hash, plain_password)
    except (VerifyMismatchError, Exception):
        return False


def create_access_token(user_id: str, role: str, expires_minutes: int | None = None) -> str:
    """Mint a signed JWT token with unique JTI, explicit expiration, and algorithm."""
    settings = get_settings()
    ttl = expires_minutes or settings.jwt_expire_minutes
    now = datetime.now(UTC)
    payload = {
        "sub": user_id,
        "role": role,
        "jti": str(uuid.uuid4()),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=ttl)).timestamp()),
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def is_token_revoked(jti: str | None, db: Session) -> bool:
    if not jti:
        return True
    if shared_cache_store.get_ttl(f"revoked:{jti}"):
        return True
    return db.get(RevokedToken, jti) is not None


def revoke_token_payload(payload: dict, db: Session) -> None:
    jti = payload.get("jti")
    sub = payload.get("sub")
    if not jti or not sub:
        return
    shared_cache_store.set_ttl(f"revoked:{jti}", "1", ttl_seconds=7200)
    if db.get(RevokedToken, jti) is None:
        db.add(RevokedToken(jti=jti, user_id=sub))
        db.commit()


def decode_access_token(token: str, db: Session | None = None) -> dict:
    """Verify JWT signature, expiry, and revocation status strictly with configured algorithm."""
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "exp", "role", "jti"]},
        )
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    if db is not None and is_token_revoked(payload.get("jti"), db):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has been revoked; please log in again",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return payload


def get_current_user_with_token(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: Session = Depends(get_db),
) -> tuple[User, dict]:
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    payload = decode_access_token(credentials.credentials, db=db)
    user = db.get(User, payload["sub"])
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account not found or inactive",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user, payload


def get_current_user(
    auth_ctx: tuple[User, dict] = Depends(get_current_user_with_token),
) -> User:
    return auth_ctx[0]


def authenticate_ws_token(token: str | None, db: Session) -> User | None:
    """Verify JWT passed to WebSocket connection without raising HTTPException."""
    if not token:
        return None
    try:
        payload = decode_access_token(token, db=db)
        user = db.get(User, payload["sub"])
        if user is None or not user.is_active:
            return None
        return user
    except HTTPException:
        return None


def require_roles(*allowed_roles: str) -> Callable[[User], User]:
    """Dependency enforcing Role-Based Access Control (RBAC)."""

    def _role_checker(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{current_user.role}' lacks permission for this action",
            )
        return current_user

    return _role_checker
