"""Social Food Community Agent (chat moderation, polls, deterministic vote aggregation)."""

from __future__ import annotations

from collections import Counter
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.agents.llm_client import StructuredLLMClient, load_agent_prompt
from backend.app.integrations.swiggy_mcp.client import SwiggyMCPClient
from backend.app.models.entities import Circle, CircleMember, FoodItem, Message, Poll, PollVote, User
from backend.app.schemas.contracts import CircleSummary, PollOptionDraft, PollSuggestions
from backend.app.security.guards import moderate_social_message, sanitize_text, wrap_untrusted_text


class SocialAgent:
    """Agent 4: Real-time community chat moderation and tamper-resistant food polls."""

    def __init__(self, llm_client: StructuredLLMClient | None = None) -> None:
        self.system_prompt = load_agent_prompt("social.txt")
        self.llm = llm_client or StructuredLLMClient()

    def post_message(self, db: Session, circle_id: str, user: User, raw_content: str) -> dict[str, Any]:
        is_member = db.scalar(
            select(CircleMember).where(CircleMember.circle_id == circle_id, CircleMember.user_id == user.id)
        )
        if not is_member:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Join the circle before posting messages",
            )

        mod_status, mod_reason = moderate_social_message(raw_content)
        if mod_status == "blocked":
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Message blocked: {mod_reason}")

        safe_content = sanitize_text(raw_content, max_length=2000)
        msg = Message(
            circle_id=circle_id,
            sender_id=user.id,
            sender_name=user.full_name,
            content=safe_content,
            moderation_status=mod_status,
        )
        db.add(msg)
        db.commit()
        db.refresh(msg)
        return {
            "id": msg.id,
            "circle_id": msg.circle_id,
            "sender_id": msg.sender_id,
            "sender_name": msg.sender_name,
            "content": msg.content,
            "moderation_status": msg.moderation_status,
            "created_at": msg.created_at.isoformat(),
        }

    def create_poll(
        self,
        db: Session,
        circle_id: str,
        user: User,
        question: str,
        option_labels: list[str],
        allow_vote_change: bool = False,
    ) -> dict[str, Any]:
        is_member = db.scalar(
            select(CircleMember).where(CircleMember.circle_id == circle_id, CircleMember.user_id == user.id)
        )
        if not is_member:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Join the circle before creating a poll",
            )

        cleaned_options = []
        seen = set()
        for idx, label in enumerate(option_labels):
            safe_lbl = sanitize_text(label, max_length=120)
            if not safe_lbl or safe_lbl.lower() in seen:
                continue
            seen.add(safe_lbl.lower())
            cleaned_options.append({"id": f"opt_{idx + 1}", "label": safe_lbl})

        if len(cleaned_options) < 2:
            raise HTTPException(status_code=400, detail="Poll requires at least 2 distinct non-empty options")

        poll = Poll(
            circle_id=circle_id,
            creator_id=user.id,
            question=sanitize_text(question, max_length=280),
            options=cleaned_options,
            allow_vote_change=allow_vote_change,
        )
        db.add(poll)
        db.commit()
        db.refresh(poll)
        return self.get_poll_summary(db, poll)

    def cast_vote(self, db: Session, poll_id: str, user: User, option_id: str) -> dict[str, Any]:
        poll = db.get(Poll, poll_id)
        if poll is None:
            raise HTTPException(status_code=404, detail="Poll not found")
        if poll.is_closed:
            raise HTTPException(status_code=400, detail="Poll is closed")

        is_member = db.scalar(
            select(CircleMember).where(CircleMember.circle_id == poll.circle_id, CircleMember.user_id == user.id)
        )
        if not is_member:
            raise HTTPException(status_code=403, detail="Only circle members can vote in this poll")

        valid_option_ids = {opt["id"] for opt in poll.options}
        if option_id not in valid_option_ids:
            raise HTTPException(status_code=400, detail=f"Invalid option_id '{option_id}'")

        existing_vote = db.scalar(
            select(PollVote).where(PollVote.poll_id == poll_id, PollVote.user_id == user.id)
        )
        if existing_vote is not None:
            if not poll.allow_vote_change:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Duplicate vote rejected: user has already voted in this poll",
                )
            existing_vote.option_id = option_id
            db.commit()
            return self.get_poll_summary(db, poll)

        vote = PollVote(poll_id=poll_id, user_id=user.id, option_id=option_id)
        db.add(vote)
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Duplicate vote rejected") from exc

        return self.get_poll_summary(db, poll)

    @staticmethod
    def get_poll_summary(db: Session, poll: Poll) -> dict[str, Any]:
        """Compute poll vote tallies strictly from actual persisted PollVote rows."""
        votes = db.scalars(select(PollVote.option_id).where(PollVote.poll_id == poll.id)).all()
        counts = Counter(votes)
        total_votes = len(votes)

        tallied_options = [
            {
                "id": opt["id"],
                "label": opt["label"],
                "votes": counts.get(opt["id"], 0),
                "share_pct": round((counts.get(opt["id"], 0) / total_votes) * 100.0, 1) if total_votes else 0.0,
            }
            for opt in poll.options
        ]
        tallied_options.sort(key=lambda o: o["votes"], reverse=True)
        leader = tallied_options[0] if total_votes > 0 and tallied_options else None

        return {
            "agent": "SocialAgent",
            "poll_id": poll.id,
            "circle_id": poll.circle_id,
            "question": poll.question,
            "allow_vote_change": poll.allow_vote_change,
            "is_closed": poll.is_closed,
            "total_votes": total_votes,
            "options": tallied_options,
            "leading_choice": leader,
            "created_at": poll.created_at.isoformat(),
        }

    def close_poll(self, db: Session, poll_id: str, actor: User) -> dict[str, Any]:
        poll = db.get(Poll, poll_id)
        if poll is None:
            raise HTTPException(status_code=404, detail="Poll not found")
        member = db.scalar(
            select(CircleMember).where(CircleMember.circle_id == poll.circle_id, CircleMember.user_id == actor.id)
        )
        is_mod = member is not None and member.role == "moderator"
        if poll.creator_id != actor.id and not is_mod and actor.role != "admin":
            raise HTTPException(status_code=403, detail="Only poll creator, circle moderator, or admin can close a poll")
        poll.is_closed = True
        db.commit()
        db.refresh(poll)
        summary = self.get_poll_summary(db, poll)
        if summary["leading_choice"]:
            mcp = SwiggyMCPClient()
            matched = mcp.search_restaurants(query=summary["leading_choice"]["label"].split()[0])
            summary["winning_restaurant_suggestions"] = matched.get("restaurants", [])[:3]
        return summary

    def summarize_circle(self, db: Session, circle_id: str, user: User) -> dict[str, Any]:
        is_member = db.scalar(
            select(CircleMember).where(CircleMember.circle_id == circle_id, CircleMember.user_id == user.id)
        )
        if not is_member:
            raise HTTPException(status_code=403, detail="Join the circle before summarizing discussion")

        msgs = db.scalars(
            select(Message)
            .where(Message.circle_id == circle_id, Message.moderation_status != "blocked")
            .order_by(Message.created_at.desc())
            .limit(20)
        ).all()
        polls = db.scalars(
            select(Poll).where(Poll.circle_id == circle_id).order_by(Poll.created_at.desc()).limit(3)
        ).all()
        poll_summaries = [self.get_poll_summary(db, p) for p in polls]
        leading = next((ps["leading_choice"] for ps in poll_summaries if ps["leading_choice"]), None)
        suggested_restaurants = []
        if leading:
            mcp = SwiggyMCPClient()
            suggested_restaurants = mcp.search_restaurants(query=leading["label"].split()[0]).get("restaurants", [])[:3]

        circle_obj = db.get(Circle, circle_id)
        chat_lines = [f"{m.sender_name}: {m.content}" for m in reversed(msgs[:8])]
        wrapped_chat = wrap_untrusted_text("\n".join(chat_lines) or "No recent messages.", "UNTRUSTED_USER_INPUT")
        llm_res = self.llm.generate(
            "social.txt",
            {
                "task": "circle_summary",
                "circle_name": circle_obj.name if circle_obj else circle_id,
                "chat_excerpt": wrapped_chat,
                "leading_choice": leading["label"] if leading else None,
            },
            CircleSummary,
            user_id=user.id,
            cache_public=False,
        )
        ai_summary = llm_res.data.model_dump() if llm_res.data else {
            "headline": f"{circle_obj.name if circle_obj else 'Circle'} meal coordination summary",
            "key_themes": [leading["label"]] if leading else ["Group meal coordination"],
            "leading_option": leading["label"] if leading else None,
            "recommended_next_step": "Review active polls and launch a draft Group Order.",
        }

        return {
            "agent": "SocialAgent",
            "circle_id": circle_id,
            "recent_message_count": len(msgs),
            "recent_highlights": [
                {"sender_name": m.sender_name, "content": m.content, "created_at": m.created_at.isoformat()}
                for m in reversed(msgs[:5])
            ],
            "active_polls": poll_summaries,
            "leading_meal_choice": leading,
            "suggested_restaurants": suggested_restaurants,
            "ai_summary": ai_summary,
            "ai_source": llm_res.source,
            "ai_latency_ms": llm_res.latency_ms,
            "degraded": llm_res.degraded,
        }

    def suggest_polls(
        self,
        db: Session,
        circle_id: str,
        user: User,
        *,
        meal_slot: str = "lunch",
        budget_inr: float = 150.0,
    ) -> dict[str, Any]:
        """Return draft poll options for user review; never writes Poll rows without explicit approval."""
        is_member = db.scalar(
            select(CircleMember).where(CircleMember.circle_id == circle_id, CircleMember.user_id == user.id)
        )
        if not is_member:
            raise HTTPException(status_code=403, detail="Join the circle before generating poll drafts")

        circle_obj = db.get(Circle, circle_id)
        dishes = db.scalars(
            select(FoodItem)
            .where(FoodItem.is_available.is_(True), FoodItem.price_inr <= budget_inr)
            .limit(6)
        ).all()
        dish_names = [d.name for d in dishes] or ["High-Protein Paneer Rice Bowl", "Millet Masala Dosa + Sambar"]

        llm_res = self.llm.generate(
            "social.txt",
            {
                "task": "poll_suggestions",
                "circle_name": circle_obj.name if circle_obj else circle_id,
                "meal_slot": meal_slot,
                "budget_inr": budget_inr,
                "safe_dishes": dish_names,
            },
            PollSuggestions,
            user_id=user.id,
            cache_public=True,
        )
        if llm_res.data is not None and isinstance(llm_res.data, PollSuggestions):
            drafts = llm_res.data.model_dump()
        else:
            drafts = PollSuggestions(
                draft_requires_user_approval=True,
                suggestions=[
                    PollOptionDraft(
                        question=f"Top {meal_slot} pick under Rs {int(budget_inr)}?",
                        options=dish_names[:3] if len(dish_names) >= 2 else [dish_names[0], "Chef Special Veg Bowl"],
                        rationale=f"Matched to circle budget cap (Rs {int(budget_inr)}) for {meal_slot}.",
                    )
                ],
            ).model_dump()

        return {
            "agent": "SocialAgent",
            "circle_id": circle_id,
            "ai_source": llm_res.source,
            "ai_latency_ms": llm_res.latency_ms,
            "degraded": llm_res.degraded,
            **drafts,
        }
