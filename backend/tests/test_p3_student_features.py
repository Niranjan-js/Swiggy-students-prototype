"""Phase 3 tests: Budget Mode, Routine Modes, Hostel Onboarding, Invite Codes, Fair Split Settle-Up, Cross-College Circles, Streaks, Campus Leaderboard, and Mess-Closed Forecast."""

from __future__ import annotations

import pytest

from backend.app.database.migrations import run_schema_migrations
from backend.tests.conftest import auth_headers, register_user


@pytest.mark.integration
def test_budget_mode_routine_modes_and_hostel_onboarding(client):
    u = register_user(client, email="p3_student@campus.edu", full_name="Ritvik P3", campus="IIT South Campus")
    h = auth_headers(u["access_token"])

    upd = client.put(
        "/users/preferences",
        headers=h,
        json={
            "diet_type": "vegetarian",
            "allergies": [{"ingredient": "peanuts", "severity": "severe"}],
            "budget_min": 60.0,
            "budget_max": 160.0,
            "daily_budget_inr": 260.0,
            "routine_mode": "gym_day",
            "hostel_or_pg": "Hostel Block 7",
            "meal_timing_profile": "night_owl",
            "allow_cross_college_circles": True,
            "protein_preference": "higher",
            "primary_goal": "high_protein",
        },
    )
    assert upd.status_code == 200, upd.text
    me = client.get("/users/me", headers=h).json()
    assert me["daily_budget_inr"] == 260.0
    assert me["routine_mode"] == "gym_day"
    assert me["hostel_or_pg"] == "Hostel Block 7"
    assert me["meal_timing_profile"] == "night_owl"
    assert me["allow_cross_college_circles"] is True

    # Budget Mode ranks by protein_per_100_inr while keeping peanut allergy strictly excluded
    rec_resp = client.post(
        "/nutrition/recommend",
        headers=h,
        json={"budget_inr": 150.0, "budget_mode": True, "routine_mode": "exam_week", "top_k": 5},
    )
    assert rec_resp.status_code == 200
    recs = rec_resp.json()["recommendations"]
    assert len(recs) >= 3
    p_ratios = [r["protein_per_100_inr"] for r in recs]
    assert p_ratios == sorted(p_ratios, reverse=True)
    assert all("peanuts" not in r["allergens"] for r in recs)
    assert all(r["routine_mode"] == "exam_week" for r in recs)


@pytest.mark.integration
def test_shareable_invite_code_fair_split_arithmetic_and_settle_up(client):
    org = register_user(client, email="p3_org@campus.edu", full_name="Org P3")
    m1 = register_user(client, email="p3_m1@campus.edu", full_name="Member One")
    m2 = register_user(client, email="p3_m2@campus.edu", full_name="Member Two")
    ho = auth_headers(org["access_token"])
    h1 = auth_headers(m1["access_token"])
    h2 = auth_headers(m2["access_token"])

    created = client.post(
        "/group-orders",
        headers=ho,
        json={"restaurant_id": "rest_greenbowl", "delivery_address": "Hostel 7 Main Gate"},
    )
    assert created.status_code == 201
    go = created.json()
    gid = go["group_id"]
    code = go["invite_code"]
    assert code.startswith("NC-")

    # Unauthenticated invite join MUST fail 401
    assert client.post(f"/group-orders/join/{code}").status_code == 401

    # Two peers join via auth-gated shareable invite link
    assert client.post(f"/group-orders/join/{code}", headers=h1).status_code == 200
    assert client.post(f"/group-orders/join/{code}", headers=h2).status_code == 200

    # Add different item quantities so split includes odd fractions of fees & 10% offer
    client.post(f"/group-orders/{gid}/items", headers=ho, json={"item_id": "item_paneer_rice", "quantity": 2})  # 270
    client.post(f"/group-orders/{gid}/items", headers=h1, json={"item_id": "item_vegan_soya_pulao", "quantity": 2})  # 240
    client.post(f"/group-orders/{gid}/items", headers=h2, json={"item_id": "item_paneer_rice", "quantity": 1})  # 135

    # Track settle-up status (tracking only)
    settle_res = client.post(f"/group-orders/{gid}/settle", headers=h1, json={"settled": True})
    assert settle_res.status_code == 200
    s_body = settle_res.json()
    m1_row = next(mb for mb in s_body["member_breakdown"] if mb["user_id"] == m1["user_id"])
    assert m1_row["payment_settled"] is True

    # Confirm order and verify exact zero-drift split arithmetic
    conf = client.post(
        f"/group-orders/{gid}/confirm",
        headers=ho,
        json={"explicit_confirmation": True, "offer_code": "CAMPUSGROUP10", "idempotency_key": f"p3-split-{gid}"},
    )
    assert conf.status_code == 200
    c_body = conf.json()
    assert c_body["subtotal"] == 645.0
    assert c_body["discount"] == 64.5
    assert c_body["fees"] == 30.0
    assert c_body["final_total"] == round(645.0 + 30.0 - 64.5, 2)
    payable_sum = round(sum(m["payable_inr"] for m in c_body["member_breakdown"]), 2)
    assert payable_sum == c_body["final_total"]


@pytest.mark.integration
def test_cross_college_circles_streaks_campus_leaderboard_and_mess_signal(client, db_session):
    u1 = register_user(client, email="cc_north@north.edu", full_name="North Student", campus="IIT North Campus")
    u2 = register_user(client, email="cc_south@south.edu", full_name="South Student", campus="IIT South Campus")
    h1 = auth_headers(u1["access_token"])
    h2 = auth_headers(u2["access_token"])

    # Organizer/member creates an opt-in cross-college circle
    cc = client.post(
        "/circles",
        headers=h1,
        json={
            "name": "Inter-Campus Protein Coders",
            "description": "Cross-college healthy late-night study community",
            "diet_scope": "vegetarian",
            "cuisines": ["North Indian", "Healthy"],
            "taste_tags": ["high_protein", "balanced"],
            "is_cross_college": True,
        },
    )
    assert cc.status_code == 201
    cc_id = cc.json()["id"]

    # Student u2 with default allow_cross_college_circles=False should not receive cross-college circles
    before = client.get("/circles", headers=h2).json()
    assert all(c["circle_id"] != cc_id for c in before["recommended_circles"])

    # Opt-in u2 to cross-college circles (strictly public preferences only)
    client.put("/users/preferences", headers=h2, json={"allow_cross_college_circles": True, "allergies": [{"ingredient": "peanuts", "severity": "severe"}]})
    after = client.get("/circles", headers=h2).json()
    assert any(c["circle_id"] == cc_id for c in after["recommended_circles"])
    assert "peanuts" not in str(after).lower()

    # Log healthy meal feedback -> increments streak
    fb = client.post("/nutrition/feedback", headers=h1, json={"item_id": "item_paneer_rice", "event_type": "ordered", "rating": 5.0})
    assert fb.status_code == 201
    assert fb.json()["healthy_streak_days"] >= 2

    # Claim valid reward point & verify campus leaderboard aggregates by campus
    client.post(
        "/rewards/claim",
        headers=h1,
        json={"activity": "balanced_streak_milestone", "reference_id": "streak-day-2"},
    )
    clb = client.get("/rewards/campus-leaderboard", headers=h2)
    assert clb.status_code == 200
    rows = clb.json()["campus_leaderboard"]
    assert any(r["campus"] == "IIT North Campus" and r["total_points"] >= 40 for r in rows)

    # Forecast demand with mess_closed_flag=True shows higher demand than normal slot
    normal_fc = client.post(
        "/forecast/demand",
        headers=h1,
        json={"day_of_week": 2, "hour": 13, "meal_slot": "lunch", "exam_week_flag": False, "mess_closed_flag": False},
    ).json()
    mess_fc = client.post(
        "/forecast/demand",
        headers=h1,
        json={"day_of_week": 2, "hour": 13, "meal_slot": "lunch", "exam_week_flag": True, "mess_closed_flag": True},
    ).json()
    assert mess_fc["signals_applied"]["mess_closed_flag"] is True
    assert sum(c["predicted_orders"] for c in mess_fc["category_predictions"]) > sum(
        c["predicted_orders"] for c in normal_fc["category_predictions"]
    )

    # Confirm migration 002 idempotency on already-populated DB
    assert isinstance(run_schema_migrations(db_session.get_bind()), list)
