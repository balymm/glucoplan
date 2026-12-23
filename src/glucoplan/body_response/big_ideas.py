"""Load BIG IDEAs Lab (PhysioNet, v1.1.3) into the same tables as CGMacros.

Task: [W2-T2] external test of M3. Owner: Kospan Kamazhay.

Expected layout in data/raw/big_ideas/:

    Demographics.csv            ID, Gender, HbA1c
    001/Dexcom_001.csv          Dexcom G6 export; rows with Event Type == "EGV"
    001/Food_Log_001.csv        date, time, time_begin, ..., calorie, total_carb,
                                dietary_fiber, sugar, protein, total_fat
    ...
    016/...

Food-log rows with the same time_begin are one meal; their macros are summed.
Several logs leave fat empty, and participant 003's log has no header and no
fat or fibre columns. Missing fat is estimated from energy:
(kcal - 4*carbs - 4*protein) / 9, never below zero (flag: fat_estimated).
BIG IDEAs has no meal type, so it is taken from the hour (breakfast 05-11,
lunch 11-16, dinner 17-22, otherwise snack). There is no Libre, heart rate or
METs, and the only person fields are sex and HbA1c. Subjects are numbered
1001-1016 so they never collide with CGMacros ids.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

SUBJECT_OFFSET = 1000
HEADERLESS_COLUMNS = ["date", "time", "time_begin", "logged_food", "amount", "unit", "searched_food",
                      "calorie", "total_carb", "sugar", "protein"]


def meal_type_from_hour(hour: float) -> str:
    if 5 <= hour < 11:
        return "breakfast"
    if 11 <= hour < 16:
        return "lunch"
    if 17 <= hour < 22:
        return "dinner"
    return "snack"


def _load_dexcom(path: Path, subject: int) -> pd.DataFrame:
    raw = pd.read_csv(path, low_memory=False)
    ts_col = next(c for c in raw.columns if c.startswith("Timestamp"))
    g_col = next(c for c in raw.columns if c.startswith("Glucose Value"))
    egv = raw[raw["Event Type"] == "EGV"].copy()
    g = egv[g_col].astype(str).str.strip().replace({"Low": "40", "High": "400"})
    out = pd.DataFrame({
        "subject": subject,
        "timestamp": pd.to_datetime(egv[ts_col], errors="coerce"),
        "dexcom": pd.to_numeric(g, errors="coerce"),
    }).dropna(subset=["timestamp", "dexcom"])
    out = out.sort_values("timestamp").drop_duplicates("timestamp")
    for col in ["libre", "hr", "mets", "activity_kcal"]:
        out[col] = np.nan
    return out[["subject", "timestamp", "libre", "dexcom", "hr", "mets", "activity_kcal"]]


def _load_food_log(path: Path, subject: int) -> pd.DataFrame:
    raw = pd.read_csv(path)
    raw.columns = [c.strip() for c in raw.columns]
    if "time_begin" not in raw.columns:
        # participant 003 (v1.1.2): no header row, 11 columns and no fat or fibre
        raw = pd.read_csv(path, header=None, names=HEADERLESS_COLUMNS)
    for col in ["dietary_fiber", "total_fat"]:
        if col not in raw.columns:
            raw[col] = np.nan
    raw["timestamp"] = pd.to_datetime(raw["time_begin"], errors="coerce")
    raw = raw.dropna(subset=["timestamp"])
    num = {"calorie": "kcal", "total_carb": "carbs", "protein": "protein", "total_fat": "fat", "dietary_fiber": "fiber"}
    for src in num:
        raw[src] = pd.to_numeric(raw[src], errors="coerce")
    meals = raw.groupby("timestamp").agg(
        kcal=("calorie", lambda s: s.sum(min_count=1)),
        carbs=("total_carb", lambda s: s.sum(min_count=1)),
        protein=("protein", lambda s: s.sum(min_count=1)),
        fat=("total_fat", lambda s: s.sum(min_count=1)),
        fiber=("dietary_fiber", lambda s: s.sum(min_count=1)),
    ).reset_index()
    meals[["kcal", "carbs", "protein"]] = meals[["kcal", "carbs", "protein"]].fillna(0)
    # Several participants left fat empty (003 has no fat column at all). Where fat is missing,
    # it is estimated from the energy left over: (kcal - 4*carbs - 4*protein) / 9, never below 0.
    est = ((meals["kcal"] - 4 * meals["carbs"] - 4 * meals["protein"]) / 9).clip(lower=0)
    meals["fat_estimated"] = meals["fat"].isna().astype(int)
    meals["fat"] = meals["fat"].fillna(est)
    meals.insert(0, "subject", subject)
    hour = meals["timestamp"].dt.hour + meals["timestamp"].dt.minute / 60
    meals["meal_type"] = hour.map(meal_type_from_hour)
    meals["amount_consumed"] = np.nan
    return meals[["subject", "timestamp", "meal_type", "kcal", "carbs", "protein", "fat", "fiber", "amount_consumed",
                  "fat_estimated"]]


def load_big_ideas(root: str | Path):
    """Return (cgm, meals, bio) in the CGMacros table format."""
    root = Path(root)
    cgm_parts, meal_parts = [], []
    for folder in sorted(p for p in root.iterdir() if p.is_dir() and p.name.isdigit()):
        pid = int(folder.name)
        subject = SUBJECT_OFFSET + pid
        dex = folder / f"Dexcom_{folder.name}.csv"
        log = folder / f"Food_Log_{folder.name}.csv"
        if not dex.exists() or not log.exists():
            continue
        cgm_parts.append(_load_dexcom(dex, subject))
        meal_parts.append(_load_food_log(log, subject))
    if not cgm_parts:
        raise FileNotFoundError(f"No BIG IDEAs participant folders under {root}")
    demo = pd.read_csv(root / "Demographics.csv")
    bio = pd.DataFrame({
        "subject": SUBJECT_OFFSET + demo["ID"].astype(int),
        "a1c": pd.to_numeric(demo["HbA1c"], errors="coerce"),
        "female": demo["Gender"].astype(str).str.upper().str[0].map({"F": 1.0, "M": 0.0}),
    })
    for col in ["age", "bmi", "fasting_glucose", "insulin", "triglycerides", "hdl"]:
        bio[col] = np.nan
    bio["status"] = pd.cut(bio["a1c"], [0, 5.7, 6.5, 100], labels=["healthy", "prediabetes", "t2d"], right=False).astype(str)
    return pd.concat(cgm_parts, ignore_index=True), pd.concat(meal_parts, ignore_index=True), bio
