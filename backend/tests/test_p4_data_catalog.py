"""Phase 4 tests: expanded Indian student food catalog (200+ items), multi-campus circles, demo personas, events, and idempotent seeding."""

from __future__ import annotations

import pytest
from sqlalchemy import func, select

from backend.app.database.seed import seed_database
from backend.app.models.entities import Circle, Event, FoodItem
from backend.tests.conftest import auth_headers
from ml.datasets.campus_data import DEMO_PERSONAS, FOOD_CATALOG, SYNTHETIC_CIRCLES, SYNTHETIC_EVENTS


@pytest.mark.unit
def test_p4_catalog_and_circle_scale_and_labels():
    assert len(FOOD_CATALOG) >= 200
    assert len(FOOD_CATALOG) == len({item["id"] for item in FOOD_CATALOG})
    restaurants = {item["restaurant_id"] for item in FOOD_CATALOG}
    assert len(restaurants) >= 10

    names_lower = " ".join(item["name"].lower() for item in FOOD_CATALOG)
    for staple in ("poha", "dosa", "idli", "rajma", "chole", "khichdi", "paneer", "sattu", "biryani"):
        assert staple in names_lower, f"Expected Indian campus staple '{staple}' in catalog"

    assert all(item.get("is_synthetic") is True for item in FOOD_CATALOG)
    assert all(item.get("data_origin") == "synthetic_campus_catalog_v2" for item in FOOD_CATALOG)

    assert len(SYNTHETIC_CIRCLES) >= 15
    campuses = {c["campus"] for c in SYNTHETIC_CIRCLES if not c.get("is_cross_college")}
    assert len(campuses) >= 4
    assert any(c.get("is_cross_college") for c in SYNTHETIC_CIRCLES)

    assert len(DEMO_PERSONAS) >= 8
    assert len(SYNTHETIC_EVENTS) >= 5
    statuses = {ev["verification_status"] for ev in SYNTHETIC_EVENTS}
    assert {"verified", "proposed"} <= statuses


@pytest.mark.integration
def test_p4_demo_bootstrap_personas_events_and_idempotency(client, db_session):
    # Verify database has full P4 catalog & circles seeded
    item_count = db_session.scalar(select(func.count()).select_from(FoodItem))
    circle_count = db_session.scalar(select(func.count()).select_from(Circle))
    assert item_count >= 200
    assert circle_count >= 15

    # Re-seeding must be 100% idempotent
    second_seed = seed_database(db_session, include_demand_history=False)
    assert second_seed["food_items_added"] == 0
    assert second_seed["circles_added"] == 0

    boot1 = client.post("/demo/bootstrap")
    assert boot1.status_code == 200, boot1.text
    boot2 = client.post("/demo/bootstrap")
    assert boot2.status_code == 200, boot2.text

    event_count = db_session.scalar(select(func.count()).select_from(Event))
    assert event_count >= len(SYNTHETIC_EVENTS)

    personas_resp = client.get("/demo/personas")
    assert personas_resp.status_code == 200
    personas = personas_resp.json()["personas"]
    assert len(personas) == len(DEMO_PERSONAS)

    # Switch to gluten-sensitive exam_week persona at IIT South Campus
    sw = client.post("/demo/switch-persona", json={"email": "ananya@campus.edu"})
    assert sw.status_code == 200, sw.text
    sw_data = sw.json()
    assert sw_data["campus"] == "IIT South Campus"
    assert sw_data["is_synthetic"] is True

    h = auth_headers(sw_data["access_token"])
    rec = client.post("/nutrition/recommend", headers=h, json={"budget_inr": 140.0, "top_k": 5})
    assert rec.status_code == 200, rec.text
    rec_json = rec.json()
    assert rec_json["is_synthetic"] is True
    assert rec_json["data_origin"] == "synthetic_campus_catalog_v2"
    assert "gluten" in rec_json["applied_constraints"]["allergies_enforced"]
    for r in rec_json["recommendations"]:
        assert "gluten" not in [a.lower() for a in r.get("allergens", [])]
