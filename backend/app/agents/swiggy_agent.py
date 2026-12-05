"""Swiggy Integration AI Agent mediating authorized MCP discovery & order tracking."""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException

from backend.app.agents.llm_client import load_agent_prompt
from backend.app.integrations.swiggy_mcp.client import SwiggyMCPClient, SwiggyMCPError


class SwiggyIntegrationAgent:
    """Agent 9: Authorized Swiggy MCP restaurant search and order tracking."""

    def __init__(self, mcp_client: SwiggyMCPClient | None = None) -> None:
        self.system_prompt = load_agent_prompt("swiggy.txt")
        self.mcp = mcp_client or SwiggyMCPClient()

    def search_restaurants(
        self,
        *,
        query: str = "",
        cuisine: str | None = None,
        diet_type: str | None = None,
        max_price_inr: float | None = None,
        restaurant_id: str | None = None,
    ) -> dict[str, Any]:
        try:
            data = self.mcp.search_restaurants(
                query=query,
                cuisine=cuisine,
                diet_type=diet_type,
                max_price_inr=max_price_inr,
                restaurant_id=restaurant_id,
            )
        except SwiggyMCPError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

        return {
            "agent": "SwiggyIntegrationAgent",
            "intent": "discover_restaurants",
            "mode": data.get("mode"),
            "is_live_swiggy_order": data.get("is_live_swiggy_order", False),
            "notice": data.get("notice", ""),
            "restaurant_results": data.get("restaurants", data.get("result", [])),
            "menu_results": data.get("menu_items", []),
            "cart_status": "not_created",
            "confirmation_required": True,
            "transaction_status": "none",
        }

    def track_order(self, order_ref: str) -> dict[str, Any]:
        try:
            data = self.mcp.track_order(order_ref)
        except SwiggyMCPError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

        return {
            "agent": "SwiggyIntegrationAgent",
            "intent": "track_order",
            "order": data,
            "confirmation_required": False,
            "transaction_status": data.get("status", "unknown"),
        }
