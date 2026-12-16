"""POST /glucose-response: M3 prediction of the post-meal glucose response.

Owner: Kospan Kamazhay (M3). Shared review (api/).

The model file is read from the GLUCOPLAN_M3_MODEL environment variable
(default: models/m3_iauc_libre.joblib, written by
`python -m glucoplan.body_response.run`). If the model or the ML packages are
missing (for example in the slim weight-forecast Docker image), the route
answers 503 and the rest of the API keeps working: the M3 code is imported
only when the route is called.
"""
from __future__ import annotations

import os
from functools import lru_cache
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

router = APIRouter(tags=["Glucose response (M3)"])
Nonnegative = Annotated[float, Field(ge=0)]
DEFAULT_MODEL = "models/m3_iauc_libre.joblib"


class StrictInput(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class GlucoseProfile(StrictInput):
    age: int = Field(ge=18, le=100)
    female: bool
    bmi: float = Field(gt=10, lt=80)
    a1c: float = Field(gt=3, lt=20, description="HbA1c, %")
    fasting_glucose: float | None = Field(default=None, gt=30, lt=600, description="mg/dL")


class MealInput(StrictInput):
    carbs_g: Nonnegative
    protein_g: Nonnegative
    fat_g: Nonnegative
    fiber_g: Nonnegative | None = None
    kcal: Nonnegative | None = None
    meal_type: Literal["breakfast", "lunch", "dinner", "snack"] = "lunch"
    hour: float = Field(default=13, ge=0, lt=24)


class GlucoseRequest(StrictInput):
    profile: GlucoseProfile
    meals: list[MealInput] = Field(min_length=1, max_length=500)


class GlucoseResponse(BaseModel):
    target: str
    unit: str
    predictions: list[float]
    model_meals: int
    model_people: int
    note: str = "Research model trained on CGMacros; decision support only, not medical advice."


@lru_cache(maxsize=1)
def _load(path: str):
    from glucoplan.body_response.model import load_model

    return load_model(path)


def get_model():
    path = os.getenv("GLUCOPLAN_M3_MODEL", DEFAULT_MODEL)
    if not os.path.exists(path):
        raise HTTPException(503, "M3 model not available: train it with glucoplan.body_response.run")
    try:
        return _load(path)
    except ImportError as exc:
        raise HTTPException(503, "M3 dependencies are not installed in this image") from exc


@router.post("/glucose-response")
def glucose_response(request: GlucoseRequest) -> GlucoseResponse:
    """Predicted 2-hour glucose response for each meal, for one person."""
    bundle = get_model()
    import numpy as np
    import pandas as pd

    from glucoplan.body_response.recipes import predict_meals

    meals = pd.DataFrame(
        {
            "meal_type": [m.meal_type for m in request.meals],
            "hour": [m.hour for m in request.meals],
            "carbs": [m.carbs_g for m in request.meals],
            "protein": [m.protein_g for m in request.meals],
            "fat": [m.fat_g for m in request.meals],
            "fiber": [np.nan if m.fiber_g is None else m.fiber_g for m in request.meals],
            "kcal": [4 * m.carbs_g + 4 * m.protein_g + 9 * m.fat_g if m.kcal is None else m.kcal
                     for m in request.meals],
        }
    )
    for col in ["baseline", "pre_trend", "pre_mets", "pre_hr", "mins_since_prev", "prev_carbs"]:
        meals[col] = np.nan
    p = request.profile
    profile = {"age": p.age, "female": float(p.female), "bmi": p.bmi, "a1c": p.a1c}
    if p.fasting_glucose is not None:
        profile["fasting_glucose"] = p.fasting_glucose
    preds = predict_meals(bundle, meals, profile)
    target = bundle["target"]
    unit = "mg/dL" if target == "rise" else "mg/dL*min"
    return GlucoseResponse(target=target, unit=unit, predictions=[round(float(x), 1) for x in preds],
                           model_meals=bundle["n_meals"], model_people=bundle["n_people"])
