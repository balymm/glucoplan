"""Validated request and prediction interface for the frozen M1 models."""
import json
from pathlib import Path
from typing import Literal

import joblib
import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, model_validator

from .prepare_data import ROOT
from .stage3 import digest

DIET_FIELDS = ["daily_kcal", "daily_carbs_g", "daily_protein_g", "daily_fat_g", "daily_fibre_g", "daily_sugars_g"]
EXTRA_FIELDS = ["hypertension_history", "cigarette_status", "sitting_minutes_day", *DIET_FIELDS]
MODEL_DIR = ROOT / "data/processed/m1/final"


class RiskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    age_years: StrictInt = Field(ge=20)
    sex_nhanes: StrictInt = Field(ge=1, le=2)
    height_cm: float = Field(gt=0)
    weight_kg: float = Field(gt=0)
    waist_cm: float = Field(gt=0)
    known_diabetes: StrictBool
    taking_insulin: StrictBool
    taking_diabetic_pills: StrictBool
    pregnancy_status: Literal["not_pregnant", "pregnant", "unknown", "not_applicable"]
    model_variant: Literal["auto", "extended", "compact"] = "auto"
    hypertension_history: StrictBool | None = None
    cigarette_status: Literal["below_100_lifetime", "former", "current"] | None = None
    sitting_minutes_day: float | None = Field(default=None, ge=0, lt=1440)
    diet_recall_reliable: StrictBool | None = None
    daily_kcal: float | None = Field(default=None, ge=0)
    daily_carbs_g: float | None = Field(default=None, ge=0)
    daily_protein_g: float | None = Field(default=None, ge=0)
    daily_fat_g: float | None = Field(default=None, ge=0)
    daily_fibre_g: float | None = Field(default=None, ge=0)
    daily_sugars_g: float | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def eligible(self):
        if self.known_diabetes or self.taking_insulin or self.taking_diabetic_pills:
            raise ValueError("This screening model excludes known diabetes and reported insulin/diabetic-pill treatment")
        expected = "not_pregnant" if self.sex_nhanes == 2 else "not_applicable"
        if self.pregnancy_status != expected:
            raise ValueError("Pregnancy eligibility must be resolved; this model does not support pregnancy")
        supplied = [getattr(self, field) is not None for field in DIET_FIELDS]
        if any(supplied) and (not all(supplied) or self.diet_recall_reliable is not True):
            raise ValueError("Diet inputs require all six totals from one reliable previous-day recall")
        return self

    def feature_row(self):
        values = {"age_topcoded": min(self.age_years, 80), "sex_nhanes": self.sex_nhanes,
                  "bmi": self.weight_kg / (self.height_cm / 100) ** 2, "waist_cm": self.waist_cm,
                  "hypertension_history": float(self.hypertension_history) if self.hypertension_history is not None else np.nan,
                  "cigarette_status": {"below_100_lifetime": 0, "former": 1, "current": 2}.get(self.cigarette_status, np.nan),
                  "sitting_minutes_day": self.sitting_minutes_day if self.sitting_minutes_day is not None else np.nan}
        values.update({name: getattr(self, name) if getattr(self, name) is not None else np.nan for name in DIET_FIELDS})
        if not np.isfinite(values["bmi"]) or values["bmi"] <= 0:
            raise ValueError("Height/weight do not yield a finite positive BMI")
        # NHANES numeric/categorical codes were float columns at fit time.
        # Keep that dtype for sklearn's strict imputer type checks.
        return pd.DataFrame([values], dtype=float)


class RiskService:
    def __init__(self, folder=MODEL_DIR):
        folder = Path(folder)
        self.freeze = json.loads((folder / "freeze.json").read_text())
        self.models = {}
        for variant, info in self.freeze["models"].items():
            path = folder / info["file"]
            if digest(path) != info["sha256"]:
                raise ValueError("Frozen M1 artifact checksum mismatch")
            self.models[variant] = joblib.load(path)

    def predict(self, request: RiskRequest):
        variant = request.model_variant
        if variant == "auto":
            variant = "extended" if any(getattr(request, field) is not None for field in EXTRA_FIELDS) else "compact"
        info = self.freeze["models"][variant]
        frame = request.feature_row()[info["features"]]
        probability = float(self.models[variant].predict_proba(frame)[0, 1])
        if not np.isfinite(probability) or not 0 <= probability <= 1:
            raise ValueError("Model produced an invalid probability")
        missing = frame.columns[frame.isna().any()].tolist()
        outside = [field for field, (low, high) in info["ranges"].items()
                   if pd.notna(frame[field].iloc[0]) and not low <= frame[field].iloc[0] <= high]
        warnings = ["Research screening estimate for current elevated HbA1c; not a diagnosis or future-diabetes forecast.",
                    "Performance for Almaty users is unvalidated.",
                    "Overall recall does not apply uniformly to age groups; this prototype cannot rule out disease."]
        if missing:
            warnings.append("Some additional inputs were imputed using development-trained preprocessing.")
        if outside:
            warnings.append("Some inputs fall outside the observed development ranges; reliability is unknown.")
        if variant == "compact" and any(getattr(request, field) is not None for field in EXTRA_FIELDS):
            warnings.append("Additional questionnaire/diet inputs are ignored by the requested compact model.")
        return {"probability_elevated_hba1c": probability, "screen_positive": probability >= info["threshold"],
                "threshold": info["threshold"], "model_variant": variant,
                "model_version": self.freeze["version"] + "-" + variant,
                "contract_version": "m1-extended-v1" if variant == "extended" else "m1-profile-v1",
                "calibration": info["calibration"], "missing_inputs": missing,
                "outside_training_range": outside, "warnings": warnings}
