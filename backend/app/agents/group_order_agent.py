"""Group Order AI Agent: multi-member coordination, dietary safety, exact billing, and confirmed placement."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.agents.llm_client import load_agent_prompt
from backend.app.integrations.swiggy_mcp.client import SwiggyMCPClient, SwiggyMCPError
from backend.app.models.entities import (
    Allergy,
    AuditLog,
    DemandHistory,
    DietaryPreference,
    FoodItem,
    GroupOrder,
    GroupOrderItem,
    GroupOrderMember,
    User,
)
from ml.recommendation.engine import DIET_HIERARCHY, normalize_allergens, normalize_diet

STANDARD_DELIVERY_AND_PLATFORM_FEE_INR = 30.0


class GroupOrderAgent:
    """Agent 5: Group food order coordination with deterministic arithmetic and MCP safety."""

    def __init__(self, mcp_client: SwiggyMCPClient | None = None) -> None:
        self.system_prompt = load_agent_prompt("group_order.txt")
        self.mcp = mcp_client or SwiggyMCPClient()

    def create_group_order(
        self,
        db: Session,
        *,
        organizer: User,
        restaurant_id: str,
        delivery_address: str,
        circle_id: str | None = None,
        invited_user_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        restaurant_item = db.scalar(select(FoodItem).where(FoodItem.restaurant_id == restaurant_id))
        if restaurant_item is None:
            raise HTTPException(status_code=404, detail=f"Unknown restaurant_id '{restaurant_id}'")

        order = GroupOrder(
            organizer_id=organizer.id,
            circle_id=circle_id,
            restaurant_id=restaurant_id,
            restaurant_name=restaurant_item.restaurant_name,
            delivery_address=delivery_address.strip(),
            status="draft",
            invite_code=f"NC-{uuid.uuid4().hex[:6].upper()}",
        )
        db.add(order)
        db.flush()

        # Organizer is automatically a member
        db.add(GroupOrderMember(order_id=order.id, user_id=organizer.id, role="organizer"))
        for uid in set(invited_user_ids or []):
            if uid == organizer.id:
                continue
            invited_user = db.get(User, uid)
            if invited_user is None:
                db.rollback()
                raise HTTPException(status_code=404, detail=f"Invited user '{uid}' does not exist")
            db.add(GroupOrderMember(order_id=order.id, user_id=uid, role="member"))

        db.add(
            AuditLog(
                actor_user_id=organizer.id,
                action="group_order_created",
                resource_type="group_order",
                resource_id=order.id,
                status="success",
                details={"restaurant_id": restaurant_id},
            )
        )
        db.commit()
        db.refresh(order)
        return self.summarize_order(db, order)

    def invite_member(self, db: Session, *, order_id: str, actor: User, target_user_id: str) -> dict[str, Any]:
        order = db.get(GroupOrder, order_id)
        if order is None:
            raise HTTPException(status_code=404, detail="Group order not found")
        if order.organizer_id != actor.id:
            raise HTTPException(status_code=403, detail="Only the group order organizer can invite members")
        if order.status in ("confirmed", "cancelled"):
            raise HTTPException(status_code=400, detail=f"Cannot invite members when order is '{order.status}'")

        target = db.get(User, target_user_id)
        if target is None:
            raise HTTPException(status_code=404, detail="Target user not found")

        existing = db.scalar(
            select(GroupOrderMember).where(
                GroupOrderMember.order_id == order_id, GroupOrderMember.user_id == target_user_id
            )
        )
        if existing is None:
            db.add(GroupOrderMember(order_id=order_id, user_id=target_user_id, role="member"))
            db.commit()
        return self.summarize_order(db, order)

    def add_item(
        self,
        db: Session,
        *,
        order_id: str,
        user: User,
        item_id: str,
        quantity: int = 1,
    ) -> dict[str, Any]:
        order = db.get(GroupOrder, order_id)
        if order is None:
            raise HTTPException(status_code=404, detail="Group order not found")
        if order.status in ("confirmed", "cancelled"):
            raise HTTPException(status_code=400, detail=f"Cannot modify items when order status is '{order.status}'")

        membership = db.scalar(
            select(GroupOrderMember).where(
                GroupOrderMember.order_id == order_id, GroupOrderMember.user_id == user.id
            )
        )
        if membership is None and order.organizer_id != user.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: user is not a member of this group order",
            )

        item = db.get(FoodItem, item_id)
        if item is None:
            raise HTTPException(status_code=404, detail=f"Menu item '{item_id}' not found")
        if not item.is_available:
            raise HTTPException(status_code=400, detail=f"Menu item '{item.name}' is currently unavailable")

        # Restaurant compatibility check (Blueprint Section 3 Module 4)
        if item.restaurant_id != order.restaurant_id:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Restaurant mismatch: group order is for '{order.restaurant_name}' ({order.restaurant_id}), "
                    f"but '{item.name}' belongs to '{item.restaurant_name}' ({item.restaurant_id})"
                ),
            )

        # Enforce user's dietary and allergy restrictions deterministically
        diet_pref = db.scalar(select(DietaryPreference).where(DietaryPreference.user_id == user.id))
        user_diet = normalize_diet(diet_pref.diet_type if diet_pref else "non_vegetarian")
        allowed_diets = DIET_HIERARCHY[user_diet]
        if normalize_diet(item.diet_type) not in allowed_diets:
            raise HTTPException(
                status_code=400,
                detail=f"Dietary conflict: '{item.name}' is {item.diet_type}, incompatible with user diet '{user_diet}'",
            )

        user_allergies = normalize_allergens(
            db.scalars(select(Allergy.ingredient).where(Allergy.user_id == user.id)).all()
        )
        item_allergens = normalize_allergens(item.allergens) | normalize_allergens(item.cross_contact_risk)
        conflict = user_allergies & item_allergens
        if conflict:
            raise HTTPException(
                status_code=400,
                detail=f"Allergy conflict: '{item.name}' contains/risks {', '.join(sorted(conflict))}",
            )
        if not item.ingredients_known and user_allergies:
            raise HTTPException(
                status_code=400,
                detail=f"Safety guard: '{item.name}' has unknown ingredients and cannot be auto-verified for user allergies",
            )

        line_total = round(float(item.price_inr) * quantity, 2)
        order_item = GroupOrderItem(
            order_id=order.id,
            user_id=user.id,
            item_id=item.id,
            item_name=item.name,
            quantity=quantity,
            unit_price_inr=float(item.price_inr),
            line_total_inr=line_total,
            dietary_verified=True,
        )
        db.add(order_item)
        db.flush()

        self._recompute_totals(db, order, offer_code=order.applied_offer_code)
        db.commit()
        db.refresh(order)
        return self.summarize_order(db, order)

    def _recompute_totals(self, db: Session, order: GroupOrder, offer_code: str | None = None) -> None:
        items = db.scalars(select(GroupOrderItem).where(GroupOrderItem.order_id == order.id)).all()
        subtotal = round(sum(float(i.line_total_inr) for i in items), 2)
        fees = STANDARD_DELIVERY_AND_PLATFORM_FEE_INR if subtotal > 0 else 0.0
        discount = 0.0
        applied_code = None
        if offer_code and subtotal > 0:
            discount, applied_code, _ = self.mcp.evaluate_offer(subtotal, offer_code)

        order.subtotal_inr = subtotal
        order.fees_inr = fees
        order.discount_inr = discount
        order.applied_offer_code = applied_code
        order.final_total_inr = round(max(0.0, subtotal + fees - discount), 2)

    def confirm_order(
        self,
        db: Session,
        *,
        order_id: str,
        actor: User,
        explicit_confirmation: bool,
        idempotency_key: str,
        offer_code: str | None = None,
    ) -> dict[str, Any]:
        order = db.get(GroupOrder, order_id)
        if order is None:
            raise HTTPException(status_code=404, detail="Group order not found")
        if order.organizer_id != actor.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only the group order organizer can confirm and place the order",
            )
        if not explicit_confirmation:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Explicit user confirmation (`explicit_confirmation=true`) is required before placing order",
            )

        # Idempotent replay check
        existing_same_key = db.scalar(select(GroupOrder).where(GroupOrder.idempotency_key == idempotency_key))
        if existing_same_key is not None:
            if existing_same_key.id != order.id:
                raise HTTPException(status_code=409, detail="Idempotency key already used for another order")
            if existing_same_key.status == "confirmed":
                return self.summarize_order(db, existing_same_key)

        if order.status == "confirmed":
            return self.summarize_order(db, order)

        items = db.scalars(select(GroupOrderItem).where(GroupOrderItem.order_id == order.id)).all()
        if not items:
            raise HTTPException(status_code=400, detail="Cannot confirm an empty group order")

        try:
            self._recompute_totals(db, order, offer_code=offer_code)
        except SwiggyMCPError as exc:
            db.rollback()
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

        try:
            order.idempotency_key = idempotency_key
            mcp_resp = self.mcp.place_order(
                order_id=order.id,
                restaurant_id=order.restaurant_id,
                items=[
                    {"item_id": it.item_id, "name": it.item_name, "quantity": it.quantity, "unit_price_inr": it.unit_price_inr}
                    for it in items
                ],
                delivery_address=order.delivery_address,
                final_total_inr=order.final_total_inr,
                user_confirmed=explicit_confirmation,
                idempotency_key=idempotency_key,
            )
            order.status = "confirmed"
            order.external_order_ref = mcp_resp.get("external_order_ref") or mcp_resp.get("result", {}).get("order_ref")
            order.confirmed_at = datetime.now(UTC)

            # Log realized category demand into DemandHistory for future ML lag inference
            now_dt = datetime.now(UTC)
            slot = "breakfast" if now_dt.hour < 11 else ("lunch" if now_dt.hour < 15 else ("snack" if now_dt.hour < 19 else "dinner"))
            item_ids_in_order = [it.item_id for it in items]
            food_cats = {
                fi.id: fi.category
                for fi in db.scalars(select(FoodItem).where(FoodItem.id.in_(item_ids_in_order))).all()
            }
            cat_counts: dict[str, int] = {}
            for it in items:
                cat = food_cats.get(it.item_id, "Vegetarian meals")
                cat_counts[cat] = cat_counts.get(cat, 0) + int(it.quantity)
            for cat, qty in cat_counts.items():
                db.add(
                    DemandHistory(
                        date=now_dt.date().isoformat(),
                        hour=now_dt.hour,
                        meal_slot=slot,
                        category=cat,
                        event_flag=0,
                        festival_flag=0,
                        order_count=qty,
                        data_origin="confirmed_group_order",
                    )
                )

            db.add(
                AuditLog(
                    actor_user_id=actor.id,
                    action="group_order_confirmed",
                    resource_type="group_order",
                    resource_id=order.id,
                    status="success",
                    details={
                        "final_total_inr": order.final_total_inr,
                        "external_order_ref": order.external_order_ref,
                        "mode": mcp_resp.get("mode", "unknown"),
                    },
                )
            )
            db.commit()
            db.refresh(order)
            summary = self.summarize_order(db, order)
            summary["swiggy_transaction"] = mcp_resp
            summary["celebration"] = {
                "headline": f"Order Confirmed at {order.restaurant_name}!",
                "savings_inr": order.discount_inr,
                "participant_count": len(summary["member_breakdown"]) or len(summary["members"]),
                "message": (
                    f"Woohoo! {len(summary['members'])} campus foodies ordered together"
                    + (f" and saved ₹{order.discount_inr:.0f}!" if order.discount_inr > 0 else "!")
                ),
            }
            return summary
        except SwiggyMCPError as exc:
            # Explicit rollback so failed MCP transactions never mark order as confirmed
            db.rollback()
            order = db.get(GroupOrder, order_id)
            if order is not None:
                order.status = "failed"
                db.add(
                    AuditLog(
                        actor_user_id=actor.id,
                        action="group_order_confirm_failed",
                        resource_type="group_order",
                        resource_id=order.id,
                        status="failed",
                        details={"error": str(exc)},
                    )
                )
                db.commit()
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    def summarize_order(self, db: Session, order: GroupOrder) -> dict[str, Any]:
        members = db.scalars(select(GroupOrderMember).where(GroupOrderMember.order_id == order.id)).all()
        items = db.scalars(select(GroupOrderItem).where(GroupOrderItem.order_id == order.id)).all()
        user_ids = list({m.user_id for m in members} | {i.user_id for i in items})
        users = {u.id: u for u in db.scalars(select(User).where(User.id.in_(user_ids))).all()} if user_ids else {}

        # Per-member subtotal & exact proportional split of fees and discount
        per_user_subtotals: dict[str, float] = {}
        for it in items:
            per_user_subtotals[it.user_id] = round(per_user_subtotals.get(it.user_id, 0.0) + float(it.line_total_inr), 2)

        subtotal = round(float(order.subtotal_inr), 2)
        fees = round(float(order.fees_inr), 2)
        discount = round(float(order.discount_inr), 2)
        final_total = round(float(order.final_total_inr), 2)

        member_breakdown: list[dict[str, Any]] = []
        active_payers = [uid for uid, amt in per_user_subtotals.items() if amt > 0]
        running_payable = 0.0
        member_map = {m.user_id: m for m in members}
        for idx, uid in enumerate(active_payers):
            u_sub = per_user_subtotals[uid]
            share = (u_sub / subtotal) if subtotal > 0 else 0.0
            if idx == len(active_payers) - 1:
                u_payable = round(final_total - running_payable, 2)
                u_fee = round(fees * share, 2)
                u_disc = round(discount * share, 2)
            else:
                u_fee = round(fees * share, 2)
                u_disc = round(discount * share, 2)
                u_payable = round(max(0.0, u_sub + u_fee - u_disc), 2)
                running_payable = round(running_payable + u_payable, 2)

            m_row = member_map.get(uid)
            member_breakdown.append(
                {
                    "user_id": uid,
                    "full_name": users[uid].full_name if uid in users else uid,
                    "items_subtotal_inr": u_sub,
                    "fee_share_inr": u_fee,
                    "discount_share_inr": u_disc,
                    "payable_inr": u_payable,
                    "payment_settled": bool(getattr(m_row, "payment_settled", False)) if m_row else False,
                }
            )

        invite_code = order.invite_code
        if not invite_code:
            invite_code = f"NC-{order.id[:6].upper()}"
            order.invite_code = invite_code
            db.flush()

        return {
            "agent": "GroupOrderAgent",
            "group_id": order.id,
            "organizer_id": order.organizer_id,
            "status": order.status,
            "invite_code": invite_code,
            "restaurant_id": order.restaurant_id,
            "restaurant": order.restaurant_name,
            "delivery_address": order.delivery_address,
            "members": [
                {
                    "user_id": m.user_id,
                    "full_name": users[m.user_id].full_name if m.user_id in users else m.user_id,
                    "role": m.role,
                    "payment_ready": bool(getattr(m, "payment_ready", False)),
                    "payment_settled": bool(getattr(m, "payment_settled", False)),
                }
                for m in members
            ],
            "items": [
                {
                    "id": it.id,
                    "user_id": it.user_id,
                    "item_id": it.item_id,
                    "item_name": it.item_name,
                    "quantity": it.quantity,
                    "unit_price_inr": it.unit_price_inr,
                    "line_total_inr": it.line_total_inr,
                }
                for it in items
            ],
            "applied_offer_code": order.applied_offer_code,
            "subtotal": subtotal,
            "fees": fees,
            "discount": discount,
            "final_total": final_total,
            "member_breakdown": member_breakdown,
            "external_order_ref": order.external_order_ref,
            "requires_confirmation": order.status != "confirmed",
            "mcp_mode": self.mcp.mode if hasattr(self, "mcp") else "sandbox_fallback",
            "is_live_swiggy_order": False if not hasattr(self, "mcp") else (self.mcp.mode == "live"),
        }

    def remove_item(self, db: Session, *, order_id: str, item_row_id: str, actor: User) -> dict[str, Any]:
        order = db.get(GroupOrder, order_id)
        if order is None:
            raise HTTPException(status_code=404, detail="Group order not found")
        if order.status in ("confirmed", "cancelled"):
            raise HTTPException(status_code=400, detail=f"Cannot remove items when order is '{order.status}'")
        row = db.get(GroupOrderItem, item_row_id)
        if row is None or row.order_id != order_id:
            raise HTTPException(status_code=404, detail="Group order item not found")
        if row.user_id != actor.id and order.organizer_id != actor.id:
            raise HTTPException(status_code=403, detail="Only the item owner or order organizer can remove this item")
        db.delete(row)
        db.flush()
        self._recompute_totals(db, order, offer_code=order.applied_offer_code)
        db.commit()
        db.refresh(order)
        return self.summarize_order(db, order)

    def cancel_order(self, db: Session, *, order_id: str, actor: User) -> dict[str, Any]:
        order = db.get(GroupOrder, order_id)
        if order is None:
            raise HTTPException(status_code=404, detail="Group order not found")
        if order.organizer_id != actor.id and actor.role != "admin":
            raise HTTPException(status_code=403, detail="Only the organizer or an admin can cancel this group order")
        if order.status == "confirmed":
            raise HTTPException(status_code=400, detail="Confirmed orders cannot be cancelled via draft cancel")
        order.status = "cancelled"
        db.add(
            AuditLog(
                actor_user_id=actor.id,
                action="group_order_cancelled",
                resource_type="group_order",
                resource_id=order.id,
                status="success",
                details={},
            )
        )
        db.commit()
        db.refresh(order)
        return self.summarize_order(db, order)

    def mark_member_ready(self, db: Session, *, order_id: str, user: User, ready: bool) -> dict[str, Any]:
        order = db.get(GroupOrder, order_id)
        if order is None:
            raise HTTPException(status_code=404, detail="Group order not found")
        member = db.scalar(
            select(GroupOrderMember).where(GroupOrderMember.order_id == order_id, GroupOrderMember.user_id == user.id)
        )
        if member is None:
            raise HTTPException(status_code=403, detail="Not a member of this group order")
        member.payment_ready = ready
        db.commit()
        return self.summarize_order(db, order)

    def set_payment_settled(self, db: Session, *, order_id: str, user: User, settled: bool) -> dict[str, Any]:
        """Update peer-to-peer settle-up tracking state only (never processes real payments)."""
        order = db.get(GroupOrder, order_id)
        if order is None:
            raise HTTPException(status_code=404, detail="Group order not found")
        member = db.scalar(
            select(GroupOrderMember).where(GroupOrderMember.order_id == order_id, GroupOrderMember.user_id == user.id)
        )
        if member is None:
            raise HTTPException(status_code=403, detail="Not a member of this group order")
        member.payment_settled = settled
        db.commit()
        return self.summarize_order(db, order)

    def join_by_invite_code(self, db: Session, *, invite_code: str, user: User) -> dict[str, Any]:
        """Auth-gated join via shareable WhatsApp/group invite link code."""
        cleaned = invite_code.strip().upper()
        order = db.scalar(select(GroupOrder).where(GroupOrder.invite_code == cleaned))
        if order is None:
            raise HTTPException(status_code=404, detail=f"Invite code '{cleaned}' not found")
        if order.status in ("confirmed", "cancelled"):
            raise HTTPException(status_code=400, detail=f"Cannot join order in '{order.status}' status")
        existing = db.scalar(
            select(GroupOrderMember).where(GroupOrderMember.order_id == order.id, GroupOrderMember.user_id == user.id)
        )
        if existing is None:
            db.add(GroupOrderMember(order_id=order.id, user_id=user.id, role="member"))
            db.commit()
        return self.summarize_order(db, order)

    def split_compatible_orders(
        self,
        db: Session,
        *,
        organizer: User,
        item_ids: list[str],
        delivery_address: str,
    ) -> dict[str, Any]:
        """Partition a multi-restaurant wishlist into compatible restaurant-scoped group order plans."""
        items = db.scalars(select(FoodItem).where(FoodItem.id.in_(item_ids))).all()
        found_map = {it.id: it for it in items}
        missing = [iid for iid in item_ids if iid not in found_map]
        if missing:
            raise HTTPException(status_code=404, detail=f"Unknown item_id(s): {', '.join(missing)}")

        grouped: dict[str, list[FoodItem]] = {}
        for iid in item_ids:
            it = found_map[iid]
            grouped.setdefault(it.restaurant_id, []).append(it)

        split_plans = []
        for rest_id, rest_items in grouped.items():
            sub = round(sum(float(i.price_inr) for i in rest_items), 2)
            fees = STANDARD_DELIVERY_AND_PLATFORM_FEE_INR
            split_plans.append(
                {
                    "restaurant_id": rest_id,
                    "restaurant_name": rest_items[0].restaurant_name,
                    "delivery_address": delivery_address,
                    "items": [{"item_id": i.id, "name": i.name, "price_inr": i.price_inr} for i in rest_items],
                    "subtotal_inr": sub,
                    "estimated_fees_inr": fees,
                    "estimated_total_inr": round(sub + fees, 2),
                }
            )
        return {
            "agent": "GroupOrderAgent",
            "requires_split": len(split_plans) > 1,
            "compatible_carts": split_plans,
            "notice": "Swiggy carts require single-restaurant orders; multi-restaurant selections were partitioned safely.",
        }
