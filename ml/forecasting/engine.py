"""
Campus Demand Forecasting Engine.

Implements strict chronological splitting (zero future data leakage):
1. Feature engineering using strictly past lags (lag_1, lag_7, rolling_7_mean/std)
   plus known calendar/event/weather/poll signals at forecast time.
2. Comparison across:
   - Historical Category-Slot-DayOfWeek Moving Average Baseline
   - RandomForestRegressor (with empirical tree-variance uncertainty intervals)
   - ExtraTreesRegressor (with empirical tree-variance uncertainty intervals)
   - GradientBoostingRegressor (paired with quantile P10/P90 uncertainty estimators)
3. Expanding-window chronological validation on training data (min_train >= 60% of train),
   evaluated ONCE on a strictly held-out future chronological test split using MAE, RMSE, MAPE, and R2.
4. Supports live lagged features computed dynamically from persisted DemandHistory rows.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import ExtraTreesRegressor, GradientBoostingRegressor, RandomForestRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from ml.datasets.campus_data import DEMAND_CATEGORIES, generate_synthetic_campus_demand

DEFAULT_ARTIFACT_DIR = Path(__file__).resolve().parent.parent / "artifacts"
MODEL_ARTIFACT_PATH = DEFAULT_ARTIFACT_DIR / "demand_forecaster_v1.joblib"

NUMERIC_FEATURES = [
    "day_of_week",
    "is_weekend",
    "month",
    "hour",
    "event_flag",
    "festival_flag",
    "exam_week_flag",
    "rain_flag",
    "temperature_c",
    "poll_activity_score",
    "menu_popularity_index",
    "lag_1_orders",
    "lag_7_orders",
    "rolling_7_mean",
    "rolling_7_std",
]
CATEGORICAL_FEATURES = ["category", "meal_slot"]


def add_lagged_features(df: pd.DataFrame) -> pd.DataFrame:
    """
    Compute strictly causal lagged demand features per (category, meal_slot).
    Uses shift(1) before rolling so target order_count at t never leaks into features at t.
    """
    ordered = df.sort_values(["category", "meal_slot", "day_index"]).copy()
    grp = ordered.groupby(["category", "meal_slot"])["order_count"]
    ordered["lag_1_orders"] = grp.shift(1)
    ordered["lag_7_orders"] = grp.shift(7)
    ordered["rolling_7_mean"] = grp.transform(lambda s: s.shift(1).rolling(7, min_periods=1).mean())
    ordered["rolling_7_std"] = grp.transform(lambda s: s.shift(1).rolling(7, min_periods=2).std()).fillna(0.0)

    cleaned = ordered.dropna(subset=["lag_1_orders", "lag_7_orders", "rolling_7_mean"]).copy()
    cleaned = cleaned.sort_values(["day_index", "hour", "category"]).reset_index(drop=True)
    return cleaned


class HistoricalMovingAverageBaseline:
    """Simple interpretable baseline predicting mean by (category, meal_slot, is_weekend)."""

    def __init__(self) -> None:
        self.group_means: dict[tuple[str, str, int], float] = {}
        self.global_mean: float = 0.0

    def fit(self, X: pd.DataFrame, y: pd.Series) -> HistoricalMovingAverageBaseline:
        frame = X[["category", "meal_slot", "is_weekend"]].copy()
        frame["y"] = y.values
        self.global_mean = float(y.mean())
        self.group_means = {
            (str(k[0]), str(k[1]), int(k[2])): float(v)
            for k, v in frame.groupby(["category", "meal_slot", "is_weekend"])["y"].mean().items()
        }
        return self

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        preds = [
            self.group_means.get((str(row.category), str(row.meal_slot), int(row.is_weekend)), self.global_mean)
            for row in X.itertuples(index=False)
        ]
        return np.asarray(preds, dtype=np.float64)


def compute_regression_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, float]:
    """Compute MAE, RMSE, MAPE (%), and R2 on held-out targets."""
    mae = float(mean_absolute_error(y_true, y_pred))
    rmse = float(np.sqrt(mean_squared_error(y_true, y_pred)))
    safe_true = np.maximum(np.abs(y_true), 1.0)
    mape = float(np.mean(np.abs(y_true - y_pred) / safe_true) * 100.0)
    r2 = float(r2_score(y_true, y_pred))
    return {
        "mae": round(mae, 3),
        "rmse": round(rmse, 3),
        "mape_pct": round(mape, 2),
        "r2": round(r2, 4),
    }


def _build_preprocessor() -> ColumnTransformer:
    return ColumnTransformer(
        transformers=[
            ("num", StandardScaler(), NUMERIC_FEATURES),
            ("cat", OneHotEncoder(handle_unknown="ignore"), CATEGORICAL_FEATURES),
        ]
    )


@dataclass
class TrainedForecastBundle:
    """Serialized forecasting artifact including model, CV metrics, and test evaluation."""

    model_version: str
    best_model_name: str
    pipeline: Pipeline
    uncertainty_rf: Pipeline
    gbr_lower_10: Pipeline | None
    gbr_upper_90: Pipeline | None
    baseline_metrics: dict[str, float]
    model_comparisons: dict[str, dict[str, float]]
    category_baselines: dict[tuple[str, str], dict[str, float]]
    feature_columns: list[str]
    data_origin: str
    train_rows: int
    test_rows: int
    trained_at_utc: str
    conformal_scale_80: float = 0.22


def _expanding_chronological_folds(n_rows: int, n_splits: int = 3) -> list[tuple[np.ndarray, np.ndarray]]:
    """
    Expanding chronological folds starting only after 55% of training history
    so every fold has rich seasonal history for tree & boosting models.
    """
    start_val = int(n_rows * 0.55)
    step = max(1, (n_rows - start_val) // n_splits)
    folds: list[tuple[np.ndarray, np.ndarray]] = []
    for k in range(n_splits):
        val_start = start_val + k * step
        val_end = n_rows if k == n_splits - 1 else min(n_rows, val_start + step)
        if val_end <= val_start:
            continue
        folds.append((np.arange(0, val_start), np.arange(val_start, val_end)))
    return folds


def train_and_evaluate_forecaster(
    df_raw: pd.DataFrame | None = None,
    test_fraction: float = 0.20,
    save_path: Path | None = MODEL_ARTIFACT_PATH,
) -> TrainedForecastBundle:
    """
    Train baseline, RandomForest, ExtraTrees, and GradientBoosting on chronologically split
    campus demand data and evaluate without leakage.
    """
    raw = df_raw.copy() if df_raw is not None else generate_synthetic_campus_demand(num_days=180, seed=42)
    missing_counts = {col: int(raw[col].isna().sum()) for col in raw.columns if raw[col].isna().any()}
    if missing_counts:
        raw = raw.dropna().reset_index(drop=True)

    featured = add_lagged_features(raw)
    unique_days = sorted(featured["day_index"].unique())
    split_idx = int(len(unique_days) * (1.0 - test_fraction))
    cutoff_day = unique_days[split_idx]

    train_df = featured[featured["day_index"] < cutoff_day].reset_index(drop=True)
    test_df = featured[featured["day_index"] >= cutoff_day].reset_index(drop=True)

    feature_cols = NUMERIC_FEATURES + CATEGORICAL_FEATURES
    X_train, y_train = train_df[feature_cols], train_df["order_count"].to_numpy(dtype=np.float64)
    X_test, y_test = test_df[feature_cols], test_df["order_count"].to_numpy(dtype=np.float64)

    # 1. Baseline model
    baseline = HistoricalMovingAverageBaseline().fit(X_train, train_df["order_count"])
    baseline_test_pred = baseline.predict(X_test)
    baseline_metrics = compute_regression_metrics(y_test, baseline_test_pred)

    # 2. Candidate ML models
    candidates: dict[str, Pipeline] = {
        "random_forest": Pipeline(
            steps=[
                ("prep", _build_preprocessor()),
                (
                    "reg",
                    RandomForestRegressor(
                        n_estimators=120,
                        max_depth=14,
                        min_samples_leaf=2,
                        random_state=42,
                        n_jobs=1,
                    ),
                ),
            ]
        ),
        "extra_trees": Pipeline(
            steps=[
                ("prep", _build_preprocessor()),
                (
                    "reg",
                    ExtraTreesRegressor(
                        n_estimators=120,
                        max_depth=14,
                        min_samples_leaf=2,
                        random_state=42,
                        n_jobs=1,
                    ),
                ),
            ]
        ),
        "gradient_boosting": Pipeline(
            steps=[
                ("prep", _build_preprocessor()),
                (
                    "reg",
                    GradientBoostingRegressor(
                        n_estimators=120,
                        learning_rate=0.05,
                        max_depth=4,
                        subsample=0.85,
                        random_state=42,
                    ),
                ),
            ]
        ),
    }

    folds = _expanding_chronological_folds(len(X_train), n_splits=3)
    cv_scores: dict[str, float] = {}
    oof_scaled_residuals: dict[str, list[float]] = {}
    for name, pipe in candidates.items():
        fold_maes: list[float] = []
        scaled_res: list[float] = []
        for tr_idx, val_idx in folds:
            pipe.fit(X_train.iloc[tr_idx], y_train[tr_idx])
            val_pred = np.maximum(0.0, pipe.predict(X_train.iloc[val_idx]))
            y_val = y_train[val_idx]
            fold_maes.append(float(mean_absolute_error(y_val, val_pred)))
            scaled_res.extend((np.abs(y_val - val_pred) / np.maximum(val_pred, 8.0)).tolist())
        cv_scores[name] = float(np.mean(fold_maes))
        oof_scaled_residuals[name] = scaled_res

    # Fit all candidates on full train_df and evaluate cleanly on held-out test_df
    model_comparisons: dict[str, dict[str, float]] = {"moving_average_baseline": baseline_metrics}
    for name, pipe in candidates.items():
        pipe.fit(X_train, y_train)
        preds = np.maximum(0.0, pipe.predict(X_test))
        metrics = compute_regression_metrics(y_test, preds)
        metrics["cv_mae"] = round(cv_scores[name], 3)
        model_comparisons[name] = metrics

    best_name = min(cv_scores, key=cv_scores.get)
    best_pipe = candidates[best_name]
    rf_pipe = candidates["random_forest"]

    # Train dedicated quantile GBR models for native boosting fallback intervals
    gbr_lower = Pipeline(
        steps=[
            ("prep", _build_preprocessor()),
            ("reg", GradientBoostingRegressor(loss="quantile", alpha=0.10, n_estimators=100, max_depth=4, random_state=42)),
        ]
    ).fit(X_train, y_train)
    gbr_upper = Pipeline(
        steps=[
            ("prep", _build_preprocessor()),
            ("reg", GradientBoostingRegressor(loss="quantile", alpha=0.90, n_estimators=100, max_depth=4, random_state=42)),
        ]
    ).fit(X_train, y_train)

    # Calibrate 80% prediction interval using out-of-fold split conformal normalized residuals
    oof_arr = np.array(oof_scaled_residuals.get(best_name) or [0.22], dtype=np.float64)
    q_level = min(0.99, 0.80 * (1.0 + 1.0 / max(1, len(oof_arr))))
    conformal_scale_80 = float(np.quantile(oof_arr, q_level))

    best_test_preds = np.maximum(0.0, best_pipe.predict(X_test))
    half_width = conformal_scale_80 * np.maximum(best_test_preds, 8.0)
    lower_80 = np.maximum(0.0, best_test_preds - half_width)
    upper_80 = best_test_preds + half_width

    coverage_80 = float(np.mean((y_test >= lower_80) & (y_test <= upper_80)))
    model_comparisons[best_name]["interval_80_coverage"] = round(coverage_80, 4)
    model_comparisons[best_name]["conformal_scale_80"] = round(conformal_scale_80, 4)

    recent_tail = featured[featured["day_index"] >= (featured["day_index"].max() - 14)]
    category_baselines: dict[tuple[str, str], dict[str, float]] = {}
    for (cat, slot), grp in recent_tail.groupby(["category", "meal_slot"]):
        category_baselines[(str(cat), str(slot))] = {
            "lag_1_orders": float(grp["order_count"].iloc[-1]),
            "lag_7_orders": float(grp["order_count"].mean()),
            "rolling_7_mean": float(grp["order_count"].tail(7).mean()),
            "rolling_7_std": float(grp["order_count"].tail(7).std() or 3.0),
            "menu_popularity_index": float(grp["menu_popularity_index"].iloc[-1]),
        }

    bundle = TrainedForecastBundle(
        model_version="demand_forecaster_v2",
        best_model_name=best_name,
        pipeline=best_pipe,
        uncertainty_rf=rf_pipe,
        gbr_lower_10=gbr_lower,
        gbr_upper_90=gbr_upper,
        baseline_metrics=baseline_metrics,
        model_comparisons=model_comparisons,
        category_baselines=category_baselines,
        feature_columns=feature_cols,
        data_origin=str(raw["data_origin"].iloc[0]) if "data_origin" in raw.columns else "supplied_dataset",
        train_rows=len(train_df),
        test_rows=len(test_df),
        trained_at_utc=datetime.now(UTC).isoformat(),
        conformal_scale_80=round(conformal_scale_80, 6),
    )

    if save_path is not None:
        target_path = save_path
        if os.getenv("VERCEL") == "1" and not str(target_path).startswith("/tmp"):
            target_path = Path("/tmp/nutricircle_artifacts") / target_path.name
        try:
            target_path.parent.mkdir(parents=True, exist_ok=True)
            joblib.dump(bundle, target_path)
        except OSError:
            pass

    return bundle


class DemandForecasterService:
    """Inference wrapper loading versioned forecasting bundle and supporting live DB lags."""

    def __init__(self, artifact_path: Path = MODEL_ARTIFACT_PATH) -> None:
        self.artifact_path = artifact_path
        self._bundle: TrainedForecastBundle | None = None

    def get_bundle(self) -> TrainedForecastBundle:
        if self._bundle is not None:
            return self._bundle
        tmp_path = Path("/tmp/nutricircle_artifacts") / self.artifact_path.name
        for candidate in (self.artifact_path, tmp_path):
            if candidate.exists():
                loaded = joblib.load(candidate)
                if getattr(loaded, "model_version", "") == "demand_forecaster_v2":
                    self._bundle = loaded
                    return self._bundle
        save_target = tmp_path if os.getenv("VERCEL") == "1" else self.artifact_path
        self._bundle = train_and_evaluate_forecaster(save_path=save_target)
        return self._bundle

    @staticmethod
    def _compute_live_lags(
        live_history_rows: list[dict[str, Any]] | None,
        category: str,
        meal_slot: str,
        fallback: dict[str, float],
    ) -> tuple[dict[str, float], bool]:
        if not live_history_rows:
            return fallback, False
        matching = [
            float(r["order_count"])
            for r in live_history_rows
            if r.get("category") == category and r.get("meal_slot") == meal_slot
        ]
        if len(matching) < 2:
            return fallback, False
        tail7 = matching[-7:]
        return (
            {
                "lag_1_orders": matching[-1],
                "lag_7_orders": matching[-7] if len(matching) >= 7 else float(np.mean(matching)),
                "rolling_7_mean": float(np.mean(tail7)),
                "rolling_7_std": float(np.std(tail7)) if len(tail7) > 1 else fallback["rolling_7_std"],
                "menu_popularity_index": fallback["menu_popularity_index"],
            },
            True,
        )

    def predict_categories(
        self,
        day_of_week: int,
        hour: int,
        meal_slot: str,
        month: int = 12,
        event_flag: bool = False,
        festival_flag: bool = False,
        exam_week_flag: bool = False,
        mess_closed_flag: bool = False,
        rain_flag: bool = False,
        temperature_c: float = 26.0,
        poll_activity_by_category: dict[str, float] | None = None,
        categories: list[str] | None = None,
        live_history_rows: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Forecast demand per food category with matched model uncertainty intervals."""
        bundle = self.get_bundle()
        target_categories = categories or DEMAND_CATEGORIES
        poll_map = poll_activity_by_category or {}
        used_live_lags = False

        rows: list[dict[str, Any]] = []
        for cat in target_categories:
            fallback = bundle.category_baselines.get(
                (cat, meal_slot),
                {
                    "lag_1_orders": 35.0,
                    "lag_7_orders": 35.0,
                    "rolling_7_mean": 35.0,
                    "rolling_7_std": 4.5,
                    "menu_popularity_index": 0.80,
                },
            )
            stats, is_live = self._compute_live_lags(live_history_rows, cat, meal_slot, fallback)
            used_live_lags = used_live_lags or is_live
            rows.append(
                {
                    "day_of_week": int(day_of_week),
                    "is_weekend": int(day_of_week >= 5),
                    "month": int(month),
                    "hour": int(hour),
                    "event_flag": int(event_flag),
                    "festival_flag": int(festival_flag),
                    "exam_week_flag": int(exam_week_flag),
                    "rain_flag": int(rain_flag),
                    "temperature_c": float(temperature_c),
                    "poll_activity_score": float(np.clip(poll_map.get(cat, 0.35), 0.0, 1.0)),
                    "menu_popularity_index": stats["menu_popularity_index"],
                    "lag_1_orders": stats["lag_1_orders"],
                    "lag_7_orders": stats["lag_7_orders"],
                    "rolling_7_mean": stats["rolling_7_mean"],
                    "rolling_7_std": stats["rolling_7_std"],
                    "category": cat,
                    "meal_slot": meal_slot,
                }
            )

        X_pred = pd.DataFrame(rows)[bundle.feature_columns]
        point_preds = np.maximum(1.0, bundle.pipeline.predict(X_pred))

        # Calibrated 80% prediction intervals via out-of-fold scaled conformal residuals
        conf_scale = getattr(bundle, "conformal_scale_80", None)
        if conf_scale and float(conf_scale) > 0.0:
            half_w = float(conf_scale) * np.maximum(point_preds, 8.0)
            p10 = np.maximum(1.0, point_preds - half_w)
            p90 = point_preds + half_w
            stds = half_w / 1.2816
            interval_method = f"oof_scaled_conformal_80 ({bundle.best_model_name})"
        elif bundle.best_model_name == "gradient_boosting" and bundle.gbr_lower_10 and bundle.gbr_upper_90:
            p10 = np.maximum(1.0, np.minimum(point_preds, bundle.gbr_lower_10.predict(X_pred)))
            p90 = np.maximum(point_preds, bundle.gbr_upper_90.predict(X_pred))
            stds = (p90 - p10) / 2.56
            interval_method = "quantile_gradient_boosting_p10_p90"
        else:
            tree_pipe = bundle.pipeline if bundle.best_model_name in ("random_forest", "extra_trees") else bundle.uncertainty_rf
            X_tf = tree_pipe.named_steps["prep"].transform(X_pred)
            tree_preds = np.stack([t.predict(X_tf) for t in tree_pipe.named_steps["reg"].estimators_], axis=0)
            stds = np.std(tree_preds, axis=0)
            p10 = np.maximum(1.0, np.minimum(point_preds, np.percentile(tree_preds, 10, axis=0)))
            p90 = np.maximum(point_preds, np.percentile(tree_preds, 90, axis=0))
            interval_method = f"{bundle.best_model_name}_empirical_p10_p90"

        mess_multiplier = 1.22 if mess_closed_flag else 1.0
        predictions = []
        for idx, cat in enumerate(target_categories):
            pred_val = int(round(float(point_preds[idx]) * mess_multiplier))
            predictions.append(
                {
                    "category": cat,
                    "predicted_orders": pred_val,
                    "lower_80": int(round(float(p10[idx]) * mess_multiplier)),
                    "upper_80": int(round(float(p90[idx]) * mess_multiplier)),
                    "uncertainty_std": round(float(stds[idx]) * mess_multiplier, 2),
                }
            )
        predictions.sort(key=lambda p: p["predicted_orders"], reverse=True)

        return {
            "forecast_period": f"day_of_week={day_of_week}, slot={meal_slot}, hour={hour}",
            "category_predictions": predictions,
            "lag_source": "live_db_demand_history" if used_live_lags else "trained_recent_baseline",
            "signals_applied": {
                "event_flag": bool(event_flag),
                "festival_flag": bool(festival_flag),
                "exam_week_flag": bool(exam_week_flag),
                "mess_closed_flag": bool(mess_closed_flag),
                "rain_flag": bool(rain_flag),
            },
            "confidence_or_uncertainty": {
                "method": interval_method,
                "mean_uncertainty_std": round(float(np.mean(stds)), 2),
            },
            "model_used": bundle.best_model_name,
            "model_version": bundle.model_version,
            "evaluation_metrics": bundle.model_comparisons,
            "data_limitations": [
                f"Trained on {bundle.data_origin} ({bundle.train_rows} train rows, {bundle.test_rows} chronological test rows); NOT live Swiggy production volume.",
                "Mess-closure multiplier (+22%) is an engineering heuristic layered atop trained baseline estimates when mess_closed_flag=true.",
                "Actual event turnout and sudden menu stockouts can shift realized order volume.",
            ],
        }
