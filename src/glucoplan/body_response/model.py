"""Train the final M3 model and predict glucose response for new meals.

Task: [W1-T5]. Owner: Kospan Kamazhay.

This is the interface the optimizer and the API use:

    from glucoplan.body_response.model import load_model, predict_response
    m = load_model("models/m3_iauc.joblib")
    predict_response(m, meal={"carbs": 60, "protein": 25, "fat": 15, "fiber": 6, "kcal": 475,
                              "meal_type": "lunch", "hour": 13},
                     profile={"age": 52, "female": 1, "bmi": 31, "a1c": 6.1})

Fields that are not given (for example pre-meal glucose for a planned meal)
are left empty; XGBoost handles missing values natively.
"""
from __future__ import annotations

from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from .evaluate import make_xgb
from .features import FEATURE_SETS, build_features


def train_final(df: pd.DataFrame, target: str = "iauc", feature_set: str = "all") -> dict:
    features = FEATURE_SETS[feature_set]
    est = make_xgb()
    est.fit(df[features].astype(float), df[target].astype(float))
    return {"model": est, "features": features, "target": target, "n_meals": len(df), "n_people": df["subject"].nunique()}


def save_model(bundle: dict, path: str | Path) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(bundle, path)


def load_model(path: str | Path) -> dict:
    return joblib.load(path)


def predict_frame(bundle: dict, meals: pd.DataFrame) -> np.ndarray:
    X = meals.reindex(columns=bundle["features"]).astype(float)
    return bundle["model"].predict(X)


def predict_response(bundle: dict, meal: dict, profile: dict) -> float:
    """Predicted target (iAUC or rise) for one meal and one person."""
    row = {"subject": -1, **profile, **meal}
    row.setdefault("meal_type", "other")
    row.setdefault("hour", 13)
    for col in ["baseline", "pre_trend", "pre_mets", "pre_hr", "mins_since_prev", "prev_carbs"]:
        row.setdefault(col, np.nan)
    responses = pd.DataFrame([row])
    bio_cols = [c for c in profile] + ["subject"]
    feats = build_features(responses.drop(columns=[c for c in profile]), responses[bio_cols])
    return float(predict_frame(bundle, feats)[0])
