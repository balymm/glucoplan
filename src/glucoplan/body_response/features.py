"""Feature table for M3 and the feature groups used in the ablation.

Task: [W1-T5]. Owner: Kospan Kamazhay.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

MEAL = ["carbs", "protein", "fat", "fiber", "kcal", "net_carbs", "carb_share"]
TIME = ["hour", "is_breakfast", "is_lunch", "is_dinner", "is_snack"]
PERSON = ["age", "female", "bmi", "a1c", "fasting_glucose", "insulin", "triglycerides", "hdl"]
PRE_STATE = ["baseline", "pre_trend", "pre_mets", "pre_hr", "mins_since_prev", "prev_carbs"]

# Features shared with BIG IDEAs (for the external test in W2-T2):
# macros, time, pre-meal glucose and trend, HbA1c and sex.
SHARED_WITH_BIG_IDEAS = ["carbs", "protein", "fat", "fiber", "kcal", "net_carbs", "carb_share",
                         "hour", "is_breakfast", "is_lunch", "is_dinner", "is_snack",
                         "a1c", "female", "baseline", "pre_trend"]

FEATURE_SETS = {
    "meal": MEAL,
    "meal+time": MEAL + TIME,
    "meal+time+person": MEAL + TIME + PERSON,
    "all": MEAL + TIME + PERSON + PRE_STATE,
}


def build_features(responses: pd.DataFrame, bio: pd.DataFrame) -> pd.DataFrame:
    """Join meal responses with the person profile and add derived columns."""
    df = responses.merge(bio, on="subject", how="left")
    df["net_carbs"] = (df["carbs"] - df["fiber"].fillna(0)).clip(lower=0)
    macro_kcal = 4 * df["carbs"] + 4 * df["protein"] + 9 * df["fat"]
    df["carb_share"] = np.where(macro_kcal > 0, 4 * df["carbs"] / macro_kcal, np.nan)
    for t in ["breakfast", "lunch", "dinner", "snack"]:
        df[f"is_{t}"] = (df["meal_type"] == t).astype(int)
    for col in PERSON:
        if col not in df.columns:
            df[col] = np.nan
    return df


def clean_meals(df: pd.DataFrame, drop_overlapping: bool = False) -> pd.DataFrame:
    """Drop meals that cannot be used: no macros, zero calories, impossible values."""
    out = df.dropna(subset=["carbs", "protein", "fat"])
    out = out[(out["kcal"].fillna(0) > 0) | (out["carbs"] > 0)]
    out = out[(out["carbs"] >= 0) & (out["protein"] >= 0) & (out["fat"] >= 0)]
    if drop_overlapping:
        out = out[out["next_meal_within"] == 0]
    return out.reset_index(drop=True)
