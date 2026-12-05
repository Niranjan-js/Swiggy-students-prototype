"""Demand Forecasting AI Agent backed by live DB lag history & chronological ML models."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.agents.llm_client import load_agent_prompt
from backend.app.models.entities import DemandHistory, ForecastRecord
from ml.forecasting.engine import DemandForecasterService


class DemandForecastAgent:
    """Agent 7: Predict campus food category demand with live DB lags & uncertainty intervals."""

    def __init__(self, service: DemandForecasterService | None = None) -> None:
        self.system_prompt = load_agent_prompt("forecasting.txt")
        self.service = service or DemandForecasterService()

    def forecast(self, db: Session, params: dict[str, Any], persist: bool = True) -> dict[str, Any]:
        # Fetch recent chronological DemandHistory rows so online inference uses live lags
        history_rows = db.scalars(
            select(DemandHistory).order_by(DemandHistory.date.asc(), DemandHistory.hour.asc())
        ).all()
        live_history = [
            {
                "date": r.date,
                "hour": r.hour,
                "meal_slot": r.meal_slot,
                "category": r.category,
                "order_count": r.order_count,
            }
            for r in history_rows
        ]

        result = self.service.predict_categories(
            day_of_week=int(params["day_of_week"]),
            hour=int(params.get("hour", 13)),
            meal_slot=str(params.get("meal_slot", "lunch")),
            month=int(params.get("month", 12)),
            event_flag=bool(params.get("event_flag", False)),
            festival_flag=bool(params.get("festival_flag", False)),
            exam_week_flag=bool(params.get("exam_week_flag", False)),
            mess_closed_flag=bool(params.get("mess_closed_flag", False)),
            rain_flag=bool(params.get("rain_flag", False)),
            temperature_c=float(params.get("temperature_c", 26.0)),
            poll_activity_by_category=params.get("poll_activity_by_category"),
            categories=params.get("categories"),
            live_history_rows=live_history,
        )
        if persist:
            for item in result["category_predictions"]:
                db.add(
                    ForecastRecord(
                        forecast_period=result["forecast_period"],
                        category=item["category"],
                        predicted_orders=item["predicted_orders"],
                        lower_80=item["lower_80"],
                        upper_80=item["upper_80"],
                        model_used=result["model_used"],
                        model_version=result["model_version"],
                    )
                )
            db.commit()

        return {"agent": "DemandForecastAgent", **result}
