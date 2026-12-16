"""Connect M3 to the optimizer: fill Recipe.glucose_peak with the M3 prediction.

Task: [W1-T5] / [W2-T1] hand-off. Owner: Kospan Kamazhay.

    from glucoplan.body_response.model import load_model
    from glucoplan.body_response.recipes import fill_glucose_peaks

    m3 = load_model("models/m3_iauc_libre.joblib")
    recipes = fill_glucose_peaks(m3, recipes, profile={"age": 52, "female": 1, "bmi": 31, "a1c": 6.4})
    plan = build_plan(recipes, targets)

Notes:
- The value is the predicted 2-hour iAUC (mg/dL*min) or rise (mg/dL), depending on
  which target the model was trained on. Units differ from the carbs fallback, so fill
  every recipe, not some of them: mixing M3 values with the carbs fallback in one plan
  makes the objective meaningless. `fill_glucose_peaks` overwrites all of them.
- Recipes carry no fiber and no meal slot, so fiber is left empty and the meal is
  scored as a lunch at 13:00 by default. Pass meal_type/hour to change that.
- Pre-meal state (glucose, trend, activity) is unknown for a planned meal and stays
  empty; XGBoost handles missing values.
"""
from __future__ import annotations

from dataclasses import replace

import numpy as np
import pandas as pd

from .features import build_features
from .model import predict_frame

PROFILE_FIELDS = ["age", "female", "bmi", "a1c", "fasting_glucose", "insulin", "triglycerides", "hdl"]


def recipes_to_meals(recipes, meal_type: str = "lunch", hour: float = 13.0) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "subject": -1,
            "meal_type": meal_type,
            "hour": hour,
            "kcal": [r.kcal for r in recipes],
            "carbs": [r.carbs_g for r in recipes],
            "protein": [r.protein_g for r in recipes],
            "fat": [r.fat_g for r in recipes],
            "fiber": [getattr(r, "fiber_g", np.nan) for r in recipes],
            "baseline": np.nan,
            "pre_trend": np.nan,
            "pre_mets": np.nan,
            "pre_hr": np.nan,
            "mins_since_prev": np.nan,
            "prev_carbs": np.nan,
        }
    )


def predict_meals(bundle: dict, meals: pd.DataFrame, profile: dict) -> np.ndarray:
    unknown = set(profile) - set(PROFILE_FIELDS)
    if unknown:
        raise ValueError(f"unknown profile fields: {sorted(unknown)}; allowed: {PROFILE_FIELDS}")
    bio = pd.DataFrame([{"subject": -1, **{k: profile.get(k, np.nan) for k in PROFILE_FIELDS}}])
    feats = build_features(meals.assign(subject=-1), bio)
    # a response below zero is not meaningful for iAUC or rise
    return np.clip(predict_frame(bundle, feats), 0, None)


def fill_glucose_peaks(bundle: dict, recipes, profile: dict, meal_type: str = "lunch", hour: float = 13.0):
    """Return copies of the recipes with glucose_peak set from M3 for this person."""
    recipes = list(recipes)
    if not recipes:
        return []
    preds = predict_meals(bundle, recipes_to_meals(recipes, meal_type, hour), profile)
    return [replace(r, glucose_peak=float(p)) for r, p in zip(recipes, preds)]
