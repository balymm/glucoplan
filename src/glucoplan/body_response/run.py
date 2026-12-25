"""Run the whole M3 baseline from the command line.

Task: [W1-T5]. Owner: Kospan Kamazhay.

From the repo root:

    PYTHONPATH=src python -m glucoplan.body_response.run --data data/raw/cgmacros

Writes to data/processed/m3/ (not committed):
    meal_responses_<sensor>.csv   one row per meal with targets and features
    results_<target>_<sensor>.csv model comparison (LOPO)
    ablation_<target>_<sensor>.csv feature-group ablation
and saves two final models (not committed):
    models/m3_<target>_<sensor>.joblib       plan-time model: meal + time + person features.
                                             This is the one the optimizer and /glucose-response use,
                                             because a planned meal has no pre-meal glucose or activity.
    models/m3_<target>_<sensor>_full.joblib  all features, incl. the state before the meal
                                             (best LOPO score; for analysis and the report).
"""
from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from .data import load_cgmacros
from .evaluate import ablation, compare_models
from .features import build_features, clean_meals
from .model import save_model, train_final
from .targets import compute_meal_responses


def build_dataset(data_dir: str | Path, sensor: str = "libre", drop_overlapping: bool = False) -> pd.DataFrame:
    cgm, meals, bio = load_cgmacros(data_dir)
    responses = compute_meal_responses(cgm, meals, sensor=sensor)
    return clean_meals(build_features(responses, bio), drop_overlapping=drop_overlapping)


def main(argv=None) -> None:
    p = argparse.ArgumentParser(description="M3 glucose-response baseline on CGMacros (leave-one-person-out)")
    p.add_argument("--data", default="data/raw/cgmacros")
    p.add_argument("--out", default="data/processed/m3")
    p.add_argument("--models-dir", default="models")
    p.add_argument("--sensor", choices=["libre", "dexcom"], default="libre")
    p.add_argument("--target", choices=["iauc", "rise", "auc"], default="iauc")
    p.add_argument("--drop-overlapping", action="store_true", help="drop meals followed by another meal within 2 h")
    p.add_argument("--skip-ablation", action="store_true")
    a = p.parse_args(argv)

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    df = build_dataset(a.data, a.sensor, a.drop_overlapping)
    df.to_csv(out / f"meal_responses_{a.sensor}.csv", index=False)
    print(f"Meals with a usable 2-hour window: {len(df)} from {df['subject'].nunique()} people ({a.sensor})")

    results, _ = compare_models(df, target=a.target)
    results.to_csv(out / f"results_{a.target}_{a.sensor}.csv")
    print(f"\nLeave-one-person-out, target = {a.target}\n")
    print(results.round(3).to_string())

    if not a.skip_ablation:
        abl = ablation(df, target=a.target)
        abl.to_csv(out / f"ablation_{a.target}_{a.sensor}.csv")
        print("\nAblation (XGBoost)\n")
        print(abl.round(3).to_string())

    for suffix, feature_set in [("", "meal+time+person"), ("_full", "all")]:
        bundle = train_final(df, target=a.target, feature_set=feature_set)
        bundle["feature_set"] = feature_set
        bundle["sensor"] = a.sensor
        path = Path(a.models_dir) / f"m3_{a.target}_{a.sensor}{suffix}.joblib"
        save_model(bundle, path)
        print(f"Final model ({feature_set}) saved to {path}")


if __name__ == "__main__":
    main()
