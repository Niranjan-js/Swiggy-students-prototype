"""Idempotent database seeding for catalog items, circles, and synthetic demand history."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.models.entities import Circle, DemandHistory, FoodItem, FoodNutrition
from ml.datasets.campus_data import FOOD_CATALOG, SYNTHETIC_CIRCLES, generate_synthetic_campus_demand


def seed_database(db: Session, include_demand_history: bool = True) -> dict[str, int]:
    """Populate reference catalog, circles, and synthetic demand history idempotently."""
    added_items = 0
    existing_item_ids = set(db.scalars(select(FoodItem.id)).all())

    pending_nutrition: list[FoodNutrition] = []
    for entry in FOOD_CATALOG:
        if entry["id"] in existing_item_ids:
            continue
        item = FoodItem(
            id=entry["id"],
            name=entry["name"],
            restaurant_id=entry["restaurant_id"],
            restaurant_name=entry["restaurant_name"],
            category=entry["category"],
            cuisine=entry["cuisine"],
            diet_type=entry["diet_type"],
            price_inr=entry["price_inr"],
            ingredients=entry.get("ingredients"),
            allergens=entry.get("allergens", []),
            cross_contact_risk=entry.get("cross_contact_risk", []),
            ingredients_known=entry.get("ingredients_known", True),
            tags=entry.get("tags", []),
            meal_timings=entry.get("meal_timings", []),
            rating=entry.get("rating", 4.3),
            popularity_score=entry.get("popularity_score", 0.8),
            is_available=entry.get("is_available", True),
        )
        nutrition = FoodNutrition(
            item_id=entry["id"],
            calories=entry.get("calories"),
            protein_g=entry.get("protein_g"),
            carbs_g=entry.get("carbs_g"),
            fat_g=entry.get("fat_g"),
            fiber_g=entry.get("fiber_g"),
            nutrition_source=entry.get("nutrition_source", "verified_menu"),
        )
        db.add(item)
        pending_nutrition.append(nutrition)
        added_items += 1

    # Flush FoodItem parents strictly before child FoodNutrition FKs for PostgreSQL compatibility
    if pending_nutrition:
        db.flush()
        db.add_all(pending_nutrition)

    added_circles = 0
    existing_circle_ids = set(db.scalars(select(Circle.id)).all())
    for c in SYNTHETIC_CIRCLES:
        if c["id"] in existing_circle_ids:
            continue
        db.add(
            Circle(
                id=c["id"],
                name=c["name"],
                description=c["description"],
                diet_scope=c["diet_scope"],
                cuisines=c["cuisines"],
                taste_tags=c["taste_tags"],
                food_goals=c["food_goals"],
                budget_min=c["budget_min"],
                budget_max=c["budget_max"],
                meal_timings=c["meal_timings"],
                campus=c["campus"],
                is_cross_college=bool(c.get("is_cross_college", False)),
            )
        )
        added_circles += 1

    added_demand = 0
    if include_demand_history:
        existing_demand_count = db.scalar(select(func.count()).select_from(DemandHistory)) or 0
        if existing_demand_count == 0:
            df = generate_synthetic_campus_demand(num_days=60, seed=42)
            records = [
                DemandHistory(
                    date=row["date"],
                    hour=int(row["hour"]),
                    meal_slot=row["meal_slot"],
                    category=row["category"],
                    event_flag=int(row["event_flag"]),
                    festival_flag=int(row["festival_flag"]),
                    order_count=int(row["order_count"]),
                    data_origin=row["data_origin"],
                )
                for row in df.to_dict(orient="records")
            ]
            db.add_all(records)
            added_demand = len(records)

    db.commit()
    return {
        "food_items_added": added_items,
        "circles_added": added_circles,
        "demand_history_added": added_demand,
    }
