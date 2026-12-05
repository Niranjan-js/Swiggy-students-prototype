"""
Swiggy MCP Integration Client (Food MCP Server & Sandbox Prototyping Fallback).

Design Rules (Blueprint Section 3 Module 8, Prompt 9, Development Prompt 5):
1. Supports real MCP HTTP/JSON-RPC calls to an authorized Swiggy MCP endpoint
   using server-side bearer credentials (`SWIGGY_MCP_ACCESS_TOKEN`).
2. Enforces an explicit tool allowlist (`search_restaurants`, `get_menu`,
   `create_or_update_cart`, `place_order`, `track_order`).
3. Never fabricates production transactions: sandbox fallback responses are
   explicitly flagged with `mode = "local_sandbox"` and `is_live_swiggy_order = False`.
4. Never silently succeeds when MCP mode is `live` and the endpoint fails or is
   unconfigured — raises `SwiggyMCPError` for graceful HTTP 502/503 handling.
5. Requires explicit `user_confirmed=True` before invoking `place_order`.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

import httpx

from backend.app.config import get_settings
from ml.datasets.campus_data import FOOD_CATALOG

ALLOWED_MCP_TOOLS = frozenset(
    {
        "search_restaurants",
        "get_menu",
        "create_or_update_cart",
        "apply_offer",
        "place_order",
        "track_order",
    }
)

# Deterministic sandbox promotional offers (never invented by LLM; validated server-side)
SANDBOX_OFFERS: dict[str, dict[str, Any]] = {
    "CAMPUSGROUP10": {
        "code": "CAMPUSGROUP10",
        "description": "10% off group orders above ₹500 (max ₹150 discount)",
        "min_subtotal": 500.0,
        "discount_pct": 0.10,
        "max_discount": 150.0,
    },
    "NUTRI50": {
        "code": "NUTRI50",
        "description": "Flat ₹50 off balanced orders above ₹250",
        "min_subtotal": 250.0,
        "flat_discount": 50.0,
        "max_discount": 50.0,
    },
}


class SwiggyMCPError(RuntimeError):
    """Raised when an authorized Swiggy MCP tool call fails or is unauthorized."""

    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.status_code = status_code


class SwiggyMCPClient:
    """
    MCP client honoring Swiggy Builders Club Food MCP contract with an explicit
    allowlist and optional local sandbox fallback for offline prototyping.
    """

    def __init__(
        self,
        mode: str | None = None,
        endpoint: str | None = None,
        access_token: str | None = None,
        transport: httpx.BaseTransport | None = None,
        timeout_s: float = 12.0,
    ) -> None:
        settings = get_settings()
        self.mode = (mode or settings.swiggy_mcp_mode).strip().lower()
        self.endpoint = (endpoint if endpoint is not None else settings.swiggy_mcp_endpoint).strip()
        self._access_token = access_token if access_token is not None else settings.swiggy_mcp_access_token
        self._transport = transport
        self.timeout_s = float(timeout_s)
        self._sandbox_orders: dict[str, dict[str, Any]] = {}

    def _call_live_mcp(self, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """Execute an allowlisted JSON-RPC 2.0 `tools/call` against Swiggy MCP endpoint."""
        if tool_name not in ALLOWED_MCP_TOOLS:
            raise SwiggyMCPError(f"Tool '{tool_name}' is not in the authorized MCP allowlist", status_code=403)
        if not self.endpoint:
            raise SwiggyMCPError("SWIGGY_MCP_ENDPOINT is not configured for live MCP mode", status_code=503)
        if not self._access_token:
            raise SwiggyMCPError("Swiggy MCP OAuth/access token is missing", status_code=401)

        payload = {
            "jsonrpc": "2.0",
            "id": str(uuid.uuid4()),
            "method": "tools/call",
            "params": {"name": tool_name, "arguments": arguments},
        }
        headers = {
            "Authorization": f"Bearer {self._access_token}",
            "Content-Type": "application/json",
        }
        try:
            client_kwargs: dict[str, Any] = {"timeout": self.timeout_s}
            if self._transport is not None:
                client_kwargs["transport"] = self._transport
            with httpx.Client(**client_kwargs) as client:
                resp = client.post(self.endpoint, json=payload, headers=headers)
            if resp.status_code == 401:
                raise SwiggyMCPError("Swiggy MCP authentication rejected (401)", status_code=401)
            if resp.status_code >= 400:
                raise SwiggyMCPError(f"Swiggy MCP endpoint returned HTTP {resp.status_code}", status_code=502)
            data = resp.json()
            if "error" in data:
                raise SwiggyMCPError(f"Swiggy MCP tool error: {data['error']}", status_code=502)
            return {"mode": "live_mcp", "is_live_swiggy_order": True, "result": data.get("result", data)}
        except httpx.TimeoutException as exc:
            raise SwiggyMCPError(f"Swiggy MCP request timed out: {exc}", status_code=504) from exc
        except httpx.HTTPError as exc:
            raise SwiggyMCPError(f"Swiggy MCP connection error: {exc}", status_code=503) from exc

    def search_restaurants(
        self,
        query: str = "",
        cuisine: str | None = None,
        diet_type: str | None = None,
        max_price_inr: float | None = None,
        restaurant_id: str | None = None,
    ) -> dict[str, Any]:
        """Discover restaurants and matching menu items."""
        if self.mode == "live":
            return self._call_live_mcp(
                "search_restaurants",
                {
                    "query": query,
                    "cuisine": cuisine,
                    "diet_type": diet_type,
                    "max_price_inr": max_price_inr,
                    "restaurant_id": restaurant_id,
                },
            )
        if self.mode != "sandbox_fallback":
            raise SwiggyMCPError(f"Unsupported SWIGGY_MCP_MODE: {self.mode}", status_code=500)

        q_lower = (query or "").strip().lower()
        restaurants: dict[str, dict[str, Any]] = {}
        matched_items: list[dict[str, Any]] = []

        for item in FOOD_CATALOG:
            if not item.get("is_available", True):
                continue
            if restaurant_id and item["restaurant_id"] != restaurant_id:
                continue
            if cuisine and item["cuisine"].lower() != cuisine.lower():
                continue
            if diet_type and diet_type == "vegan" and item["diet_type"] != "vegan":
                continue
            if diet_type and diet_type == "vegetarian" and item["diet_type"] not in ("vegan", "vegetarian"):
                continue
            if max_price_inr is not None and float(item["price_inr"]) > max_price_inr:
                continue
            if q_lower:
                haystack = f"{item['name']} {item['restaurant_name']} {item['category']} {item['cuisine']}".lower()
                if q_lower not in haystack:
                    continue

            matched_items.append(
                {
                    "item_id": item["id"],
                    "name": item["name"],
                    "restaurant_id": item["restaurant_id"],
                    "restaurant_name": item["restaurant_name"],
                    "cuisine": item["cuisine"],
                    "diet_type": item["diet_type"],
                    "price_inr": item["price_inr"],
                    "calories": item.get("calories"),
                    "protein_g": item.get("protein_g"),
                    "nutrition_source": item.get("nutrition_source"),
                    "rating": item["rating"],
                }
            )
            rest = restaurants.setdefault(
                item["restaurant_id"],
                {
                    "restaurant_id": item["restaurant_id"],
                    "restaurant_name": item["restaurant_name"],
                    "cuisines": set(),
                    "avg_rating": [],
                    "matching_item_count": 0,
                },
            )
            rest["cuisines"].add(item["cuisine"])
            rest["avg_rating"].append(float(item["rating"]))
            rest["matching_item_count"] += 1

        rest_list = [
            {
                "restaurant_id": r["restaurant_id"],
                "restaurant_name": r["restaurant_name"],
                "cuisines": sorted(r["cuisines"]),
                "rating": round(sum(r["avg_rating"]) / len(r["avg_rating"]), 2),
                "matching_item_count": r["matching_item_count"],
            }
            for r in restaurants.values()
        ]
        return {
            "mode": "local_sandbox",
            "is_live_swiggy_order": False,
            "is_synthetic_catalog": True,
            "data_origin": "synthetic_campus_catalog_v2",
            "notice": "Returned from synthetic local sandbox catalog (227 Indian student items); connect authorized Swiggy MCP endpoint for live inventory.",
            "restaurants": rest_list,
            "menu_items": matched_items,
        }

    def evaluate_offer(self, subtotal_inr: float, offer_code: str | None) -> tuple[float, str | None, str]:
        """
        Validate offer code deterministically without ever fabricating discounts.
        Returns (discount_inr, normalized_code, reason).
        """
        if not offer_code:
            return 0.0, None, "No offer code applied"
        code = offer_code.strip().upper()
        offer = SANDBOX_OFFERS.get(code)
        if not offer:
            raise SwiggyMCPError(f"Invalid or unsupported offer code '{code}'", status_code=400)
        if subtotal_inr < offer["min_subtotal"]:
            raise SwiggyMCPError(
                f"Offer '{code}' requires minimum subtotal ₹{offer['min_subtotal']:.0f} (current ₹{subtotal_inr:.0f})",
                status_code=400,
            )
        if "discount_pct" in offer:
            disc = min(offer["max_discount"], subtotal_inr * offer["discount_pct"])
        else:
            disc = min(offer["max_discount"], offer.get("flat_discount", 0.0))
        return round(float(disc), 2), code, offer["description"]

    def place_order(
        self,
        *,
        order_id: str,
        restaurant_id: str,
        items: list[dict[str, Any]],
        delivery_address: str,
        final_total_inr: float,
        user_confirmed: bool,
        idempotency_key: str,
    ) -> dict[str, Any]:
        """Place order only after explicit confirmation."""
        if not user_confirmed:
            raise SwiggyMCPError("Explicit user confirmation is required before order placement", status_code=400)

        if self.mode == "live":
            return self._call_live_mcp(
                "place_order",
                {
                    "order_id": order_id,
                    "restaurant_id": restaurant_id,
                    "items": items,
                    "delivery_address": delivery_address,
                    "final_total_inr": final_total_inr,
                    "idempotency_key": idempotency_key,
                },
            )
        if self.mode != "sandbox_fallback":
            raise SwiggyMCPError(f"Unsupported SWIGGY_MCP_MODE: {self.mode}", status_code=500)

        ext_ref = f"SANDBOX-ORD-{order_id[:8].upper()}"
        record = {
            "external_order_ref": ext_ref,
            "order_id": order_id,
            "restaurant_id": restaurant_id,
            "status": "placed_in_sandbox",
            "mode": "local_sandbox",
            "is_live_swiggy_order": False,
            "final_total_inr": round(final_total_inr, 2),
            "delivery_address": delivery_address,
            "placed_at": datetime.now(UTC).isoformat(),
            "tracking_stages": [
                {"stage": "order_confirmed", "completed": True},
                {"stage": "preparing_at_kitchen", "completed": False},
                {"stage": "out_for_delivery", "completed": False},
            ],
        }
        self._sandbox_orders[order_id] = record
        self._sandbox_orders[ext_ref] = record
        return record

    def track_order(self, order_ref: str) -> dict[str, Any]:
        """Track order status via live MCP or local sandbox store."""
        if self.mode == "live":
            return self._call_live_mcp("track_order", {"order_ref": order_ref})
        if self.mode != "sandbox_fallback":
            raise SwiggyMCPError(f"Unsupported SWIGGY_MCP_MODE: {self.mode}", status_code=500)

        rec = self._sandbox_orders.get(order_ref)
        if rec is None:
            raise SwiggyMCPError(f"Order '{order_ref}' not found in Swiggy MCP store", status_code=404)
        return rec
