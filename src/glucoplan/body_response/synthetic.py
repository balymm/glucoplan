"""Write a small fake dataset in the CGMacros file layout.

Used by the tests and for a dry run of the notebook before the real data is
downloaded. The numbers are made up: never report results from this data.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd


def write_fake_cgmacros(root: str | Path, n_people: int = 8, days: int = 4, seed: int = 0) -> Path:
    rng = np.random.default_rng(seed)
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    bio_rows = []
    for pid in range(1, n_people + 1):
        a1c = rng.choice([5.3, 6.0, 7.2]) + rng.normal(0, 0.2)
        bmi = rng.normal(29, 4)
        bio_rows.append({"subject": pid, "Age": int(rng.integers(25, 70)), "Gender": rng.choice(["F", "M"]),
                         "BMI": round(bmi, 1), "A1c PDL (Lab)": round(a1c, 1),
                         "Fasting GLU - PDL (Lab)": round(70 + 12 * (a1c - 5), 0), "Insulin": round(rng.normal(10, 3), 1),
                         "Triglycerides": round(rng.normal(130, 30)), "HDL": round(rng.normal(50, 10))})
        sens = 0.6 + 0.35 * (a1c - 5) + 0.02 * (bmi - 29)

        minutes = days * 24 * 60
        ts = pd.date_range("2022-03-01", periods=minutes, freq="min")
        base = 90 + 10 * (a1c - 5)
        glucose = np.full(minutes, base) + rng.normal(0, 2, minutes).cumsum() * 0.05
        meal_rows = {}
        for d in range(days):
            for mt, hour in [("Breakfast", 8), ("lunch", 13), ("Dinner", 19), ("snack 1", 16)]:
                if mt.startswith("snack") and rng.random() < 0.5:
                    continue
                t0 = d * 1440 + hour * 60 + int(rng.integers(-30, 30))
                carbs = float(rng.uniform(10, 110))
                protein = float(rng.uniform(5, 50))
                fat = float(rng.uniform(3, 40))
                fiber = float(rng.uniform(0, 12))
                kcal = 4 * carbs + 4 * protein + 9 * fat
                peak = sens * (carbs - 0.6 * fiber) * (1 - 0.004 * fat) + rng.normal(0, 6)
                k = np.arange(0, 180)
                shape = (k / 45) * np.exp(1 - k / 45)
                end = min(t0 + 180, minutes)
                glucose[t0:end] += max(peak, 0) * shape[: end - t0]
                meal_rows[t0] = (mt, kcal, carbs, protein, fat, fiber)

        df = pd.DataFrame({"Timestamp": ts})
        libre = np.where(np.arange(minutes) % 15 == 0, np.round(glucose), np.nan)
        dexcom = np.where(np.arange(minutes) % 5 == 0, np.round(glucose + rng.normal(0, 3, minutes)), np.nan)
        df["Libre GL"] = libre
        df["Dexcom GL"] = dexcom
        df["HR"] = np.round(rng.normal(75, 8, minutes))
        df["Calories (Activity)"] = np.round(rng.uniform(1, 3, minutes), 2)
        df["METs"] = np.round(rng.uniform(1, 2.5, minutes), 1)
        for col in ["Meal Type", "Calories", "Carbs", "Protein", "Fat", "Fiber", "Amount Consumed", "Image path"]:
            df[col] = np.nan
        df["Meal Type"] = df["Meal Type"].astype(object)
        for t0, (mt, kcal, c, p, f, fi) in meal_rows.items():
            df.loc[t0, ["Meal Type", "Calories", "Carbs", "Protein", "Fat", "Fiber", "Amount Consumed"]] = [
                mt, round(kcal), round(c), round(p), round(f), round(fi), 100]
        folder = root / f"CGMacros-{pid:03d}"
        folder.mkdir(exist_ok=True)
        df.to_csv(folder / f"CGMacros-{pid:03d}.csv", index=False)
    pd.DataFrame(bio_rows).to_csv(root / "bio.csv", index=False)
    return root
