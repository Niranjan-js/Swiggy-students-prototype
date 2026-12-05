"""CampusFest AI Agent (verified campus events, festival communities, food discovery)."""

from __future__ import annotations

import re
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.agents.llm_client import StructuredLLMClient, load_agent_prompt
from backend.app.agents.nutrition_agent import NutritionAgent
from backend.app.models.entities import Circle, Event, EventMember, User
from backend.app.schemas.contracts import EventExtraction, EventStallExtracted
from backend.app.security.guards import sanitize_text, wrap_untrusted_text
from ml.forecasting.engine import DemandForecasterService


class CampusFestAgent:
    """Agent 6: Verified campus festival discovery and event-linked food coordination."""

    def __init__(self, llm_client: StructuredLLMClient | None = None) -> None:
        self.system_prompt = load_agent_prompt("campusfest.txt")
        self.llm = llm_client or StructuredLLMClient()
        self.nutrition_agent = NutritionAgent(self.llm)
        self.forecaster = DemandForecasterService()

    def create_event(
        self,
        db: Session,
        *,
        creator: User,
        title: str,
        description: str,
        location: str,
        campus: str,
        start_time,
        end_time,
        source_name: str,
        food_stalls: list[dict[str, str]],
        circle_id: str | None = None,
    ) -> dict[str, Any]:
        # Only verified organizers/admins auto-verify events; students submit as 'proposed'
        verification_status = "verified" if creator.role in ("organizer", "admin") else "proposed"
        verified_by = creator.id if verification_status == "verified" else None

        ev = Event(
            title=sanitize_text(title, max_length=200),
            description=sanitize_text(description, max_length=1000),
            location=sanitize_text(location, max_length=200),
            campus=sanitize_text(campus, max_length=120),
            start_time=start_time,
            end_time=end_time,
            organizer_id=creator.id,
            source_name=sanitize_text(source_name, max_length=160),
            verification_status=verification_status,
            verified_by=verified_by,
            food_stalls=food_stalls,
            circle_id=circle_id,
        )
        db.add(ev)
        db.flush()
        db.add(EventMember(event_id=ev.id, user_id=creator.id))
        db.commit()
        db.refresh(ev)
        return self.serialize_event(ev, attendee_count=1)

    def verify_event(self, db: Session, *, event_id: str, actor: User, status_value: str) -> dict[str, Any]:
        if actor.role not in ("organizer", "admin"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only authorized organizers or admins can verify campus events",
            )
        ev = db.get(Event, event_id)
        if ev is None:
            raise HTTPException(status_code=404, detail="Event not found")
        ev.verification_status = status_value
        ev.verified_by = actor.id
        db.commit()
        db.refresh(ev)
        attendees = len(db.scalars(select(EventMember).where(EventMember.event_id == ev.id)).all())
        return self.serialize_event(ev, attendee_count=attendees)

    def join_event(self, db: Session, *, event_id: str, user: User) -> dict[str, Any]:
        ev = db.get(Event, event_id)
        if ev is None:
            raise HTTPException(status_code=404, detail="Event not found")
        if ev.verification_status == "rejected":
            raise HTTPException(status_code=400, detail="Cannot join a rejected event")
        existing = db.scalar(
            select(EventMember).where(EventMember.event_id == event_id, EventMember.user_id == user.id)
        )
        if existing is None:
            db.add(EventMember(event_id=event_id, user_id=user.id))
            try:
                db.commit()
            except IntegrityError:
                db.rollback()
        attendees = len(db.scalars(select(EventMember).where(EventMember.event_id == ev.id)).all())
        return self.serialize_event(ev, attendee_count=attendees)

    def get_event_intelligence(self, db: Session, *, event_id: str, user: User) -> dict[str, Any]:
        ev = db.get(Event, event_id)
        if ev is None:
            raise HTTPException(status_code=404, detail="Event not found")
        attendees = len(db.scalars(select(EventMember).where(EventMember.event_id == ev.id)).all())
        recs = self.nutrition_agent.recommend_for_user(db, user, overrides={"top_k": 5})
        dow = ev.start_time.weekday()
        hour = ev.start_time.hour
        slot = "breakfast" if hour < 11 else ("lunch" if hour < 15 else ("snack" if hour < 19 else "dinner"))
        forecast = self.forecaster.predict_categories(
            day_of_week=dow,
            hour=hour,
            meal_slot=slot,
            month=ev.start_time.month,
            event_flag=True,
            festival_flag=(ev.verification_status == "verified"),
        )
        circles = db.scalars(select(Circle).where(Circle.campus == ev.campus)).all()
        return {
            "agent": "CampusFestAgent",
            "event": self.serialize_event(ev, attendee_count=attendees),
            "verification_status": ev.verification_status,
            "food_recommendations": recs["recommendations"],
            "community_suggestions": [{"id": c.id, "name": c.name} for c in circles[:3]],
            "demand_estimate": forecast,
        }

    def extract_event_from_poster(
        self,
        *,
        poster_text: str,
        user: User,
        campus: str = "IIT North Campus",
    ) -> dict[str, Any]:
        """
        Extract structured campus event fields from pasted poster text.
        CRITICAL INVARIANT: Extracted events NEVER become verified automatically;
        they are always forced to `verification_status='proposed'`.
        """
        wrapped = wrap_untrusted_text(poster_text, "UNTRUSTED_USER_INPUT")
        llm_res = self.llm.generate(
            "campusfest.txt",
            {"poster_text": wrapped, "campus": campus},
            EventExtraction,
            user_id=user.id,
            cache_public=True,
        )

        if llm_res.data is not None and isinstance(llm_res.data, EventExtraction):
            extracted = llm_res.data
        else:
            lines = [ln.strip() for ln in poster_text.splitlines() if ln.strip()]
            raw_title = lines[0][:120] if lines else "Campus Food Fest Draft"
            loc_match = re.search(r"(?:at|@|venue[:\s]+)\s*([A-Za-z0-9\s,&-]{3,60})", poster_text, re.IGNORECASE)
            src_match = re.search(r"(?:by|hosted by|club[:\s]+)\s*([A-Za-z0-9\s,&-]{3,60})", poster_text, re.IGNORECASE)
            stalls: list[EventStallExtracted] = []
            for m in re.finditer(r"([A-Za-z][A-Za-z0-9\s&-]{2,35})\s+(?:₹|Rs\.?|INR)\s*(\d{2,4})", poster_text):
                stalls.append(EventStallExtracted(name=m.group(1).strip(), specialty="Poster stall", price_inr=m.group(2)))
            extracted = EventExtraction(
                title=sanitize_text(raw_title, max_length=160) or "Campus Event Draft",
                description=sanitize_text(" ".join(lines[1:3]) or poster_text[:200], max_length=400),
                location=sanitize_text(loc_match.group(1).strip(), max_length=120) if loc_match else "Main Campus",
                source_name=sanitize_text(src_match.group(1).strip(), max_length=120) if src_match else "Poster Upload",
                food_stalls=stalls[:8],
            )

        return {
            "agent": "CampusFestAgent",
            "title": sanitize_text(extracted.title, max_length=160),
            "description": sanitize_text(extracted.description, max_length=500),
            "location": sanitize_text(extracted.location, max_length=140),
            "campus": sanitize_text(campus, max_length=120),
            "source_name": sanitize_text(extracted.source_name, max_length=120),
            "food_stalls": [s.model_dump() for s in extracted.food_stalls],
            # Strictly hardcoded regardless of LLM output or claims inside poster text
            "verification_status": "proposed",
            "verified_by": None,
            "is_verified": False,
            "ai_source": llm_res.source,
            "ai_latency_ms": llm_res.latency_ms,
            "degraded": llm_res.degraded,
        }

    @staticmethod
    def serialize_event(ev: Event, attendee_count: int = 0) -> dict[str, Any]:
        return {
            "id": ev.id,
            "title": ev.title,
            "description": ev.description,
            "location": ev.location,
            "campus": ev.campus,
            "start_time": ev.start_time.isoformat(),
            "end_time": ev.end_time.isoformat(),
            "source_name": ev.source_name,
            "verification_status": ev.verification_status,
            "is_verified": ev.verification_status == "verified",
            "food_stalls": ev.food_stalls,
            "circle_id": ev.circle_id,
            "attendee_count": attendee_count,
        }
