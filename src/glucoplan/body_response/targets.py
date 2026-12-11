"""Post-meal glucose targets and pre-meal context for every meal.

Task: [W1-T5]. Owner: Kospan Kamazhay.

For each meal at time t0 (minutes are relative to t0):

    baseline  glucose at t0 (interpolated)
    rise      max glucose in [0, 120] minus baseline            (mg/dL)
    iauc      area above baseline in [0, 120], negatives clipped (mg/dL*min)
    auc       total area under the curve in [0, 120]             (mg/dL*min)
    peak_time minute of the maximum in [0, 120]

Context (only uses information available before or at t0):

    pre_trend          slope of glucose over [-30, 0], mg/dL per min
    pre_mets           mean METs over [-60, 0]
    pre_hr             mean heart rate over [-60, 0]
    mins_since_prev    minutes since the previous logged meal (capped at 720)
    prev_carbs         carbs of the previous meal if it was within 3 hours, else 0
    hour               hour of day of the meal

Kept for filtering only (it looks into the future, so it is not a feature):

    next_meal_within   1 if another meal starts within the 120-minute window

Glucose is linearly interpolated onto a 1-minute grid between real readings
that are at most `max_gap` minutes apart; longer gaps stay empty. A meal is
kept only if the interpolated curve covers at least `min_coverage` of the
window and there is a real reading within 20 minutes before t0.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

WINDOW = 120
PRE_TREND = 30
PRE_ACTIVITY = 60


def _minutes(ts: pd.Series) -> np.ndarray:
    # works for any datetime resolution (ns in pandas 2, us in pandas 3)
    return ((ts - pd.Timestamp("1970-01-01")) // pd.Timedelta(minutes=1)).to_numpy(dtype="int64")


def _interp_with_gaps(t: np.ndarray, g: np.ndarray, grid: np.ndarray, max_gap: int) -> np.ndarray:
    """Linear interpolation that leaves NaN where neighbouring readings are > max_gap apart."""
    out = np.interp(grid, t, g, left=np.nan, right=np.nan)
    idx = np.searchsorted(t, grid, side="right")
    lo = np.clip(idx - 1, 0, len(t) - 1)
    hi = np.clip(idx, 0, len(t) - 1)
    exact = t[lo] == grid
    gap = t[hi] - t[lo]
    out[(gap > max_gap) & ~exact] = np.nan
    return out


def compute_meal_responses(
    cgm: pd.DataFrame,
    meals: pd.DataFrame,
    sensor: str = "libre",
    window: int = WINDOW,
    max_gap: int = 30,
    min_coverage: float = 0.8,
) -> pd.DataFrame:
    """Return one row per usable meal with targets and pre-meal context."""
    if sensor not in ("libre", "dexcom"):
        raise ValueError("sensor must be 'libre' or 'dexcom'")
    rows = []
    for subject, sub_meals in meals.groupby("subject"):
        sub = cgm[cgm["subject"] == subject]
        readings = sub[["timestamp", sensor]].dropna()
        if len(readings) < 10:
            continue
        # one value per minute (the first one if a minute appears twice)
        t = _minutes(readings["timestamp"])
        g = readings[sensor].to_numpy(dtype=float)
        t, first = np.unique(t, return_index=True)
        g = g[first]

        act_t = _minutes(sub["timestamp"])
        mets = sub["mets"].to_numpy(dtype=float)
        hr = sub["hr"].to_numpy(dtype=float)

        sm = sub_meals.sort_values("timestamp").reset_index(drop=True)
        meal_t = _minutes(sm["timestamp"])
        for i, m in sm.iterrows():
            t0 = meal_t[i]
            grid = np.arange(t0 - PRE_TREND, t0 + window + 1)
            curve = _interp_with_gaps(t, g, grid, max_gap)
            post = curve[PRE_TREND:]
            pre = curve[: PRE_TREND + 1]
            # a real reading shortly before the meal
            k = np.searchsorted(t, t0, side="right") - 1
            if k < 0 or t0 - t[k] > 20:
                continue
            if np.mean(~np.isnan(post)) < min_coverage or np.isnan(post[0]):
                continue
            base = post[0]
            valid = ~np.isnan(post)
            minutes = np.arange(window + 1)[valid]
            vals = post[valid]
            rise = float(np.nanmax(post) - base)
            iauc = float(np.trapezoid(np.clip(vals - base, 0, None), minutes))
            auc = float(np.trapezoid(vals, minutes))
            peak_time = int(np.arange(window + 1)[np.nanargmax(post)])

            pre_valid = ~np.isnan(pre)
            if pre_valid.sum() >= 10:
                x = np.arange(-PRE_TREND, 1)[pre_valid]
                pre_trend = float(np.polyfit(x, pre[pre_valid], 1)[0])
            else:
                pre_trend = np.nan

            in_pre = (act_t >= t0 - PRE_ACTIVITY) & (act_t < t0)
            pre_mets = float(np.nanmean(mets[in_pre])) if np.any(in_pre & ~np.isnan(mets)) else np.nan
            pre_hr = float(np.nanmean(hr[in_pre])) if np.any(in_pre & ~np.isnan(hr)) else np.nan

            if i > 0:
                gap_prev = t0 - meal_t[i - 1]
                prev_carbs = float(sm.loc[i - 1, "carbs"]) if gap_prev <= 180 else 0.0
                mins_since_prev = float(min(gap_prev, 720))
            else:
                prev_carbs, mins_since_prev = 0.0, 720.0
            next_meal_within = int(i + 1 < len(sm) and meal_t[i + 1] - t0 < window)

            rows.append(
                {
                    "subject": subject,
                    "timestamp": m["timestamp"],
                    "meal_type": m["meal_type"],
                    "kcal": m["kcal"],
                    "carbs": m["carbs"],
                    "protein": m["protein"],
                    "fat": m["fat"],
                    "fiber": m["fiber"],
                    "amount_consumed": m.get("amount_consumed", np.nan),
                    "baseline": float(base),
                    "rise": rise,
                    "iauc": iauc,
                    "auc": auc,
                    "peak_time": peak_time,
                    "pre_trend": pre_trend,
                    "pre_mets": pre_mets,
                    "pre_hr": pre_hr,
                    "mins_since_prev": mins_since_prev,
                    "prev_carbs": prev_carbs,
                    "hour": m["timestamp"].hour + m["timestamp"].minute / 60,
                    "next_meal_within": next_meal_within,
                    "sensor": sensor,
                }
            )
    return pd.DataFrame(rows)
