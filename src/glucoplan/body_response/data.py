"""Load CGMacros into two tidy tables: CGM readings and meals.

Task: [W1-T5] M3 reproduction on CGMacros. Owner: Kospan Kamazhay.

Expected layout after downloading CGMacros 1.0.0 from PhysioNet
(https://physionet.org/content/cgmacros/1.0.0/) into data/raw/cgmacros/:

    data/raw/cgmacros/
        bio.csv
        CGMacros-001/CGMacros-001.csv
        CGMacros-002/CGMacros-002.csv
        ...

The loader searches recursively, so an extra top-level folder (for example
data/raw/cgmacros/CGMacros/...) also works.

Per-participant CSV: one row per minute. Glucose columns "Libre GL"
(FreeStyle Libre Pro, sampled every 15 min) and "Dexcom GL" (Dexcom G6,
every 5 min). Meal rows have a non-empty "Meal Type" plus "Calories",
"Carbs", "Protein", "Fat", "Fiber". Fitbit columns: "HR", "METs",
"Calories (Activity)".

Column names are matched case-insensitively and with a few known aliases,
so small differences between dataset versions do not break the loader. If a
required column is missing, the error lists the columns that were found.
"""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pandas as pd

# canonical name -> accepted spellings (compared after normalisation)
CGM_COLUMNS = {
    "timestamp": ["Timestamp", "Time", "DateTime"],
    "libre": ["Libre GL", "Libre"],
    "dexcom": ["Dexcom GL", "Dexcom"],
    "hr": ["HR", "Heart Rate"],
    "mets": ["METs", "METS"],
    "activity_kcal": ["Calories (Activity)", "Activity Calories"],
    "meal_type": ["Meal Type", "MealType"],
    "kcal": ["Calories"],
    "carbs": ["Carbs", "Carbohydrates"],
    "protein": ["Protein"],
    "fat": ["Fat"],
    "fiber": ["Fiber", "Fibre"],
    "amount_consumed": ["Amount Consumed", "Amount Consumed (%)"],
}
REQUIRED_CGM = ["timestamp", "meal_type", "kcal", "carbs", "protein", "fat"]

BIO_COLUMNS = {
    "subject": ["subject", "Subject", "subject_id", "ID"],
    "age": ["Age"],
    "gender": ["Gender", "Sex"],
    "bmi": ["BMI"],
    "a1c": ["A1c PDL (Lab)", "A1c", "HbA1c"],
    "fasting_glucose": ["Fasting GLU - PDL (Lab)", "Fasting GLU", "Fasting Glucose"],
    "insulin": ["Insulin"],
    "triglycerides": ["Triglycerides"],
    "hdl": ["HDL"],
}
REQUIRED_BIO = ["subject", "a1c"]

MEAL_TYPE_MAP = {
    "breakfast": "breakfast",
    "lunch": "lunch",
    "dinner": "dinner",
    "snack": "snack",
}


def _norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(name).lower())


def _rename(df: pd.DataFrame, spec: dict[str, list[str]], required: list[str], where: str) -> pd.DataFrame:
    lookup = {_norm(c): c for c in df.columns}
    mapping = {}
    for canon, aliases in spec.items():
        for alias in aliases:
            if _norm(alias) in lookup:
                mapping[lookup[_norm(alias)]] = canon
                break
    missing = [c for c in required if c not in mapping.values()]
    if missing:
        raise KeyError(
            f"{where}: could not find columns {missing}. Columns in file: {list(df.columns)}. "
            "Add the right spelling to the alias lists in body_response/data.py."
        )
    out = df[list(mapping)].rename(columns=mapping)
    for canon in spec:
        if canon not in out.columns:
            out[canon] = np.nan
    return out


def clean_meal_type(value) -> str | float:
    """'Breakfast', 'breakfast', 'snack 1', 'Snacks' -> breakfast/lunch/dinner/snack."""
    if pd.isna(value) or str(value).strip() == "":
        return np.nan
    v = str(value).strip().lower()
    for key, canon in MEAL_TYPE_MAP.items():
        if v.startswith(key):
            return canon
    return "other"


def subject_from_path(path: Path) -> int:
    m = re.search(r"(\d+)", path.stem)
    if not m:
        raise ValueError(f"Cannot read subject id from {path.name}")
    return int(m.group(1))


def find_participant_files(root: Path) -> list[Path]:
    files = sorted(p for p in Path(root).rglob("CGMacros-*.csv") if not p.name.lower().startswith("datadictionary"))
    if not files:
        raise FileNotFoundError(
            f"No CGMacros-XXX.csv files under {root}. Download CGMacros from PhysioNet into data/raw/cgmacros/."
        )
    return files


def load_participant(path: Path) -> pd.DataFrame:
    raw = pd.read_csv(path, low_memory=False)
    df = _rename(raw, CGM_COLUMNS, REQUIRED_CGM, path.name)
    df["timestamp"] = pd.to_datetime(df["timestamp"], errors="coerce")
    df = df.dropna(subset=["timestamp"]).sort_values("timestamp").reset_index(drop=True)
    df.insert(0, "subject", subject_from_path(path))
    df["meal_type"] = df["meal_type"].map(clean_meal_type)
    return df


def load_bio(root: Path) -> pd.DataFrame:
    candidates = [p for p in Path(root).rglob("bio.csv")]
    if not candidates:
        raise FileNotFoundError(f"bio.csv not found under {root}")
    raw = pd.read_csv(candidates[0])
    bio = _rename(raw, BIO_COLUMNS, REQUIRED_BIO, "bio.csv")
    bio["subject"] = bio["subject"].astype(str).str.extract(r"(\d+)")[0].astype(int)
    if bio["gender"].notna().any():
        g = bio["gender"].astype(str).str.strip().str.upper().str[0]
        bio["female"] = g.map({"F": 1.0, "M": 0.0})
    else:
        bio["female"] = np.nan
    bio = bio.drop(columns=["gender"])
    for c in bio.columns:
        if c != "subject":
            bio[c] = pd.to_numeric(bio[c], errors="coerce")
    bio["status"] = pd.cut(
        bio["a1c"], [0, 5.7, 6.5, 100], labels=["healthy", "prediabetes", "t2d"], right=False
    ).astype(str)
    return bio


def load_cgmacros(root: str | Path, exclude_subjects: list[int] | None = None):
    """Return (cgm, meals, bio).

    cgm:   subject, timestamp, libre, dexcom, hr, mets, activity_kcal
    meals: subject, timestamp, meal_type, kcal, carbs, protein, fat, fiber, amount_consumed
    bio:   subject, age, bmi, a1c, ..., female, status
    """
    root = Path(root)
    parts = [load_participant(p) for p in find_participant_files(root)]
    allrows = pd.concat(parts, ignore_index=True)
    if exclude_subjects:
        allrows = allrows[~allrows["subject"].isin(exclude_subjects)]

    cgm_cols = ["subject", "timestamp", "libre", "dexcom", "hr", "mets", "activity_kcal"]
    cgm = allrows[cgm_cols].copy()
    for c in cgm_cols[2:]:
        cgm[c] = pd.to_numeric(cgm[c], errors="coerce")

    meal_cols = ["subject", "timestamp", "meal_type", "kcal", "carbs", "protein", "fat", "fiber", "amount_consumed"]
    meals = allrows.loc[allrows["meal_type"].notna(), meal_cols].copy()
    for c in meal_cols[3:]:
        meals[c] = pd.to_numeric(meals[c], errors="coerce")
    meals = meals.reset_index(drop=True)

    bio = load_bio(root)
    bio = bio[bio["subject"].isin(cgm["subject"].unique())].reset_index(drop=True)
    return cgm, meals, bio
