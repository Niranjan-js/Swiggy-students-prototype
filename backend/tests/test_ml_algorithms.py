"""Tests verifying ML algorithm correctness, safety invariants, and held-out accuracy."""

from __future__ import annotations

from ml.datasets.campus_data import FOOD_CATALOG, SYNTHETIC_CIRCLES
from ml.evaluation.run_evaluation import evaluate_circle_matcher, evaluate_nutrition_recommender
from ml.forecasting.engine import DemandForecasterService, add_lagged_features
from ml.matching.engine import CircleMatchEngine, PublicMatchProfile
from ml.recommendation.engine import HybridNutritionRecommender, NutritionRequest


def test_nutrition_recommender_enforces_hard_allergies_diet_and_budget():
    recommender = HybridNutritionRecommender(FOOD_CATALOG)
    req = NutritionRequest(
        diet_type="vegetarian",
        allergies=["peanuts"],
        budget_inr=150.0,
        goal="balanced",
        protein_preference="higher",
        preferred_cuisines=["North Indian"],
        taste_preferences=["high_protein", "balanced"],
        top_k=10,
    )
    res = recommender.recommend(req)
    recs = res["recommendations"]
    assert len(recs) >= 3

    for item in recs:
        assert item["diet_type"] in ("vegan", "vegetarian")
        assert item["price_inr"] <= 150.0
        assert "peanuts" not in item["allergens"]
        assert item["ingredients_known"] is True

    excluded_ids = {e["item_id"] for e in res["excluded_items"]}
    # Peanut items, chicken items, over-budget items, and unknown-ingredient items must be excluded
    assert "item_peanut_thai_bowl" in excluded_ids
    assert "item_peanut_chutney_dosa" in excluded_ids
    assert "item_poha_peanuts" in excluded_ids
    assert "item_chicken_biryani" in excluded_ids
    assert "item_mystery_fest_chaat" in excluded_ids
    assert "item_unknown_noodle_box" in excluded_ids


def test_unknown_ingredients_and_missing_nutrition_are_never_fabricated():
    recommender = HybridNutritionRecommender(FOOD_CATALOG)
    req = NutritionRequest(
        diet_type="non_vegetarian",
        allergies=[],
        budget_inr=250.0,
        goal="balanced",
        top_k=len(FOOD_CATALOG),
    )
    res = recommender.recommend(req)
    missing_ids = {m["item_id"] for m in res["missing_information"]}
    assert "item_mystery_fest_chaat" in missing_ids
    assert "item_unknown_noodle_box" in missing_ids

    by_id = {r["item_id"]: r for r in res["recommendations"]}
    assert by_id["item_unknown_noodle_box"]["calories"] is None
    assert by_id["item_unknown_noodle_box"]["protein_g"] is None
    assert by_id["item_unknown_noodle_box"]["ingredients_known"] is False
    assert any("unverified ingredients" in w.lower() for w in res["safety_warnings"])


def test_nutrition_evaluation_accuracy_and_zero_leak_safety():
    metrics = evaluate_nutrition_recommender()
    hybrid = metrics["nutricircle_hybrid_recommender"]
    baseline = metrics["popularity_baseline"]

    assert hybrid["allergen_safety_rate"] == 1.0
    assert hybrid["diet_compliance_rate"] == 1.0
    assert hybrid["budget_compliance_rate"] == 1.0
    assert hybrid["unknown_ingredient_protection_rate"] == 1.0
    assert hybrid["precision_at_5"] >= 0.75
    assert hybrid["ndcg_at_5"] >= 0.85
    assert hybrid["precision_at_5"] > baseline["precision_at_5"]
    assert hybrid["ndcg_at_5"] > baseline["ndcg_at_5"]


def test_circle_matcher_ranking_and_privacy_invariance():
    engine = CircleMatchEngine(SYNTHETIC_CIRCLES)
    vegan_profile = PublicMatchProfile(
        diet_type="vegan",
        budget_min=70.0,
        budget_max=150.0,
        cuisines=["South Indian", "North Indian", "Asian"],
        taste_tags=["vegan", "dairy_free", "light", "fiber_rich"],
        food_goals=["plant_based", "balanced"],
    )
    res = engine.match_circles(vegan_profile, top_k=3)
    top_ids = [c["circle_id"] for c in res["recommended_circles"]]
    assert top_ids[0] == "circle_vegan_green"
    assert "private" in res["privacy_notice"].lower() or "allergies" in res["privacy_notice"].lower()

    metrics = evaluate_circle_matcher()
    cm = metrics["circle_match_engine"]
    rb = metrics["random_baseline"]
    assert cm["privacy_leak_count"] == 0
    assert cm["recall_at_3"] >= 0.90
    assert cm["mrr"] >= 0.85
    assert cm["kmeans_silhouette_score"] >= 0.60
    assert cm["precision_at_3"] > rb["precision_at_3"]


def test_demand_forecaster_chronological_no_leakage_and_beats_baseline(trained_forecast_fixture):
    raw = trained_forecast_fixture["raw"]
    featured = add_lagged_features(raw)

    # Verify causal lag_1_orders strictly matches previous day's order_count for same (category, meal_slot)
    sample_grp = featured[(featured["category"] == "Biryani") & (featured["meal_slot"] == "lunch")].sort_values("day_index")
    assert len(sample_grp) > 5
    first_two = sample_grp.iloc[:2]
    assert int(first_two.iloc[1]["lag_1_orders"]) == int(first_two.iloc[0]["order_count"])

    artifact = trained_forecast_fixture["artifact"]
    bundle = trained_forecast_fixture["bundle"]

    base = bundle.model_comparisons["moving_average_baseline"]
    rf = bundle.model_comparisons["random_forest"]
    gb = bundle.model_comparisons["gradient_boosting"]

    assert rf["mae"] < base["mae"]
    assert gb["mae"] < base["mae"]
    assert rf["r2"] >= 0.90
    assert gb["r2"] >= 0.90

    service = DemandForecasterService(artifact_path=artifact)
    pred_out = service.predict_categories(
        day_of_week=5,
        hour=13,
        meal_slot="lunch",
        event_flag=True,
        festival_flag=True,
    )
    assert len(pred_out["category_predictions"]) == 6
    for row in pred_out["category_predictions"]:
        assert row["lower_80"] <= row["predicted_orders"] <= row["upper_80"]

    # Verify live DB history lags override static trained defaults
    live_rows = [
        {"category": "Biryani", "meal_slot": "lunch", "order_count": 140},
        {"category": "Biryani", "meal_slot": "lunch", "order_count": 150},
        {"category": "Biryani", "meal_slot": "lunch", "order_count": 160},
    ]
    live_pred = service.predict_categories(
        day_of_week=5,
        hour=13,
        meal_slot="lunch",
        event_flag=True,
        festival_flag=True,
        live_history_rows=live_rows,
    )
    assert live_pred["lag_source"] == "live_db_demand_history"
    best_metrics = bundle.model_comparisons[bundle.best_model_name]
    assert 0.65 <= best_metrics["interval_80_coverage"] <= 0.96
    assert "oof_scaled_conformal_80" in pred_out["confidence_or_uncertainty"]["method"]


def test_feedback_learning_cannot_bypass_safety_filters():
    recommender = HybridNutritionRecommender(FOOD_CATALOG)
    req = NutritionRequest(
        diet_type="vegetarian",
        allergies=["peanuts"],
        budget_inr=160.0,
        goal="balanced",
        top_k=10,
        feedback_scores={
            "item_peanut_thai_bowl": 1.0,
            "item_chicken_biryani": 1.0,
            "item_vegan_soya_pulao": 1.0,
        },
    )
    res = recommender.recommend(req)
    rec_ids = {r["item_id"] for r in res["recommendations"]}
    excluded_ids = {e["item_id"] for e in res["excluded_items"]}
    assert "item_peanut_thai_bowl" not in rec_ids and "item_peanut_thai_bowl" in excluded_ids
    assert "item_chicken_biryani" not in rec_ids and "item_chicken_biryani" in excluded_ids
    soya = next(r for r in res["recommendations"] if r["item_id"] == "item_vegan_soya_pulao")
    assert soya["score_breakdown"]["feedback_delta"] > 0.0


def test_circle_matcher_respects_campus_isolation_without_opt_in():
    engine = CircleMatchEngine(SYNTHETIC_CIRCLES)
    south_default = PublicMatchProfile(
        diet_type="vegetarian",
        budget_min=70.0,
        budget_max=150.0,
        cuisines=["South Indian", "North Indian"],
        taste_tags=["comfort", "budget", "balanced"],
        food_goals=["balanced", "budget_friendly"],
        campus="IIT South Campus",
        allow_cross_college=False,
    )
    out_local = engine.match_circles(south_default, top_k=5)
    assert out_local["recommended_circles"][0]["circle_id"] == "circle_iits_meals"
    assert all(not c["is_cross_college"] for c in out_local["recommended_circles"])

    south_cross = PublicMatchProfile(
        diet_type="vegan",
        budget_min=70.0,
        budget_max=170.0,
        cuisines=["South Indian", "North Indian", "Asian"],
        taste_tags=["vegan", "high_protein", "dairy_free"],
        food_goals=["plant_based", "high_protein"],
        campus="IIT South Campus",
        allow_cross_college=True,
    )
    out_cross = engine.match_circles(south_cross, top_k=5)
    assert any(c["is_cross_college"] for c in out_cross["recommended_circles"])

