"""Phase 2 Swiggy MCP contract, mocked server resilience, rollback, idempotency, and live_mcp tests."""

from __future__ import annotations

import json
import os

import httpx
import pytest

from backend.app.agents.group_order_agent import GroupOrderAgent
from backend.app.integrations.swiggy_mcp.client import ALLOWED_MCP_TOOLS, SwiggyMCPClient, SwiggyMCPError
from backend.tests.conftest import auth_headers, register_user


@pytest.mark.unit
def test_mcp_allowlist_and_mocked_live_transport():
    calls: list[dict] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        calls.append(body)
        tool = body["params"]["name"]
        if tool == "search_restaurants":
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"], "result": {"restaurants": [{"restaurant_id": "rest_greenbowl"}]}})
        if tool == "place_order":
            return httpx.Response(
                200,
                json={"jsonrpc": "2.0", "id": body["id"], "result": {"order_ref": "LIVE-SWIGGY-9988"}},
            )
        if tool == "track_order":
            return httpx.Response(
                200,
                json={"jsonrpc": "2.0", "id": body["id"], "result": {"status": "preparing_at_kitchen"}},
            )
        return httpx.Response(404, json={"error": "unknown tool"})

    mcp = SwiggyMCPClient(
        mode="live",
        endpoint="https://mcp.swiggy.example/rpc",
        access_token="secret-mcp-token",
        transport=httpx.MockTransport(_handler),
    )
    assert "place_order" in ALLOWED_MCP_TOOLS
    assert mcp.search_restaurants(query="paneer")["mode"] == "live_mcp"
    placed = mcp.place_order(
        order_id="ord_123",
        restaurant_id="rest_greenbowl",
        items=[{"item_id": "item_paneer_rice", "quantity": 1}],
        delivery_address="North Hostel Gate",
        final_total_inr=165.0,
        user_confirmed=True,
        idempotency_key="idem-mcp-live-1",
    )
    assert placed["is_live_swiggy_order"] is True
    assert placed["result"]["order_ref"] == "LIVE-SWIGGY-9988"
    assert mcp.track_order("LIVE-SWIGGY-9988")["result"]["status"] == "preparing_at_kitchen"

    # Unallowlisted tool rejected deterministically with 403
    with pytest.raises(SwiggyMCPError) as exc:
        mcp._call_live_mcp("delete_database", {})
    assert exc.value.status_code == 403


@pytest.mark.integration
def test_mcp_failures_timeout_rollback_partial_failure_and_idempotency(client, db_session):
    org = register_user(client, email="mcp_org@campus.edu", full_name="MCP Organizer", db_session=db_session)
    h = auth_headers(org["access_token"])
    create = client.post(
        "/group-orders",
        headers=h,
        json={"restaurant_id": "rest_greenbowl", "delivery_address": "Hostel Gate B"},
    ).json()
    gid = create["group_id"]
    client.post(f"/group-orders/{gid}/items", headers=h, json={"item_id": "item_paneer_rice", "quantity": 4})

    # 1. Unconfirmed order rejected cleanly without invoking MCP
    unconf = client.post(
        f"/group-orders/{gid}/confirm",
        headers=h,
        json={"explicit_confirmation": False, "idempotency_key": "unconf-key-1"},
    )
    assert unconf.status_code == 400

    from backend.app.models.entities import GroupOrder, User

    order_obj = db_session.get(GroupOrder, gid)
    user_obj = db_session.get(User, org["user_id"])

    # 2. Timeout failure during place_order -> rolls back DB cleanly and marks status="failed"
    timeout_mcp = SwiggyMCPClient(
        mode="live",
        endpoint="https://mcp.swiggy.example/rpc",
        access_token="tok",
        transport=httpx.MockTransport(lambda _r: (_ for _ in ()).throw(httpx.ReadTimeout("Timed out"))),
    )
    agent_to = GroupOrderAgent(mcp_client=timeout_mcp)
    with pytest.raises(Exception) as exc_to:
        agent_to.confirm_order(
            db_session,
            order_id=gid,
            actor=user_obj,
            explicit_confirmation=True,
            idempotency_key="key-timeout-1",
        )
    assert exc_to.value.status_code == 504
    db_session.refresh(order_obj)
    assert order_obj.status == "failed"

    # 3. Reset draft -> HTTP 500 JSON-RPC partial error rollback -> retry with working live MCP -> idempotent replay
    order_obj.status = "draft"
    db_session.commit()

    def _err_then_ok_factory():
        state = {"place_calls": 0}

        def _handler(req: httpx.Request) -> httpx.Response:
            body = json.loads(req.content.decode("utf-8"))
            if body["params"]["name"] == "search_restaurants":
                return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"], "result": {"restaurants": []}})
            state["place_calls"] += 1
            if state["place_calls"] == 1:
                return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"], "error": {"code": -32000, "message": "Kitchen offline"}})
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"], "result": {"order_ref": "MCP-LIVE-777"}})

        return state, httpx.MockTransport(_handler)

    call_state, transport = _err_then_ok_factory()
    partial_mcp = SwiggyMCPClient(
        mode="live", endpoint="https://mcp.swiggy.example/rpc", access_token="tok", transport=transport
    )
    # Search succeeds first (partial success), then place_order fails
    assert partial_mcp.search_restaurants(query="paneer")["mode"] == "live_mcp"
    agent = GroupOrderAgent(mcp_client=partial_mcp)
    with pytest.raises(Exception) as exc_rpc:
        agent.confirm_order(
            db_session,
            order_id=gid,
            actor=user_obj,
            explicit_confirmation=True,
            idempotency_key="key-rpc-fail",
        )
    assert exc_rpc.value.status_code == 502
    db_session.refresh(order_obj)
    assert order_obj.status == "failed"

    # Re-open draft and confirm -> succeeds; replayed idempotency key does NOT trigger a 3rd place_order call
    order_obj.status = "draft"
    db_session.commit()
    confirmed = agent.confirm_order(
        db_session,
        order_id=gid,
        actor=user_obj,
        explicit_confirmation=True,
        idempotency_key="key-live-ok-1",
    )
    assert confirmed["status"] == "confirmed"
    assert confirmed["external_order_ref"] == "MCP-LIVE-777"
    calls_after_confirm = call_state["place_calls"]

    replayed = agent.confirm_order(
        db_session,
        order_id=gid,
        actor=user_obj,
        explicit_confirmation=True,
        idempotency_key="key-live-ok-1",
    )
    assert replayed["external_order_ref"] == "MCP-LIVE-777"
    assert call_state["place_calls"] == calls_after_confirm


@pytest.mark.live_mcp
def test_live_swiggy_mcp_search_skip_if_unconfigured():
    endpoint = os.getenv("SWIGGY_MCP_ENDPOINT", "").strip()
    token = os.getenv("SWIGGY_MCP_ACCESS_TOKEN", "").strip()
    if not endpoint or not token:
        pytest.skip("SWIGGY_MCP_ENDPOINT/ACCESS_TOKEN unset; live Swiggy MCP test skipped")
    client = SwiggyMCPClient(mode="live", endpoint=endpoint, access_token=token)
    res = client.search_restaurants(query="paneer")
    assert res["mode"] == "live_mcp"
