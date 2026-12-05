"""Admin-only governance, moderation, role promotion, and audit endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.database.session import get_db
from backend.app.models.entities import AuditLog, Circle, Event, GroupOrder, Message, User
from backend.app.schemas.contracts import MessageModerateRequest, RoleUpdateRequest
from backend.app.security.auth import require_roles

router = APIRouter(prefix="/admin", tags=["admin"])


@router.post("/users/{user_id}/role")
def update_user_role(
    user_id: str,
    payload: RoleUpdateRequest,
    admin_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=404, detail="Target user not found")
    old_role = target.role
    target.role = payload.role
    db.add(
        AuditLog(
            actor_user_id=admin_user.id,
            action="user_role_updated",
            resource_type="user",
            resource_id=target.id,
            status="success",
            details={"old_role": old_role, "new_role": payload.role},
        )
    )
    db.commit()
    return {"user_id": target.id, "email": target.email, "role": target.role}


@router.get("/audit-logs")
def get_audit_logs(
    limit: int = Query(default=50, ge=1, le=200),
    _admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    logs = db.scalars(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit)).all()
    return {
        "audit_logs": [
            {
                "id": row.id,
                "actor_user_id": row.actor_user_id,
                "action": row.action,
                "resource_type": row.resource_type,
                "resource_id": row.resource_id,
                "status": row.status,
                "details": row.details,
                "created_at": row.created_at.isoformat(),
            }
            for row in logs
        ]
    }


@router.get("/moderation-queue")
def get_moderation_queue(
    _admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    flagged = db.scalars(
        select(Message)
        .where(Message.moderation_status.in_(["flagged", "blocked"]))
        .order_by(Message.created_at.desc())
        .limit(50)
    ).all()
    return {
        "messages": [
            {
                "id": m.id,
                "circle_id": m.circle_id,
                "sender_name": m.sender_name,
                "content": m.content,
                "moderation_status": m.moderation_status,
                "created_at": m.created_at.isoformat(),
            }
            for m in flagged
        ]
    }


@router.post("/messages/{message_id}/moderate")
def moderate_message(
    message_id: str,
    payload: MessageModerateRequest,
    admin_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    msg = db.get(Message, message_id)
    if msg is None:
        raise HTTPException(status_code=404, detail="Message not found")
    msg.moderation_status = payload.moderation_status
    db.add(
        AuditLog(
            actor_user_id=admin_user.id,
            action="message_moderated",
            resource_type="message",
            resource_id=msg.id,
            status="success",
            details={"moderation_status": payload.moderation_status},
        )
    )
    db.commit()
    return {"id": msg.id, "moderation_status": msg.moderation_status}


@router.get("/analytics")
def get_admin_analytics(
    _admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    return {
        "total_users": db.scalar(select(func.count()).select_from(User)) or 0,
        "total_circles": db.scalar(select(func.count()).select_from(Circle)) or 0,
        "confirmed_group_orders": db.scalar(
            select(func.count()).select_from(GroupOrder).where(GroupOrder.status == "confirmed")
        )
        or 0,
        "total_gmv_inr": float(
            db.scalar(
                select(func.coalesce(func.sum(GroupOrder.final_total_inr), 0.0)).where(GroupOrder.status == "confirmed")
            )
            or 0.0
        ),
        "verified_events": db.scalar(
            select(func.count()).select_from(Event).where(Event.verification_status == "verified")
        )
        or 0,
        "proposed_events": db.scalar(
            select(func.count()).select_from(Event).where(Event.verification_status == "proposed")
        )
        or 0,
    }
