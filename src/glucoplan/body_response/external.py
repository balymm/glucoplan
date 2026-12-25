"""External test of M3: train on CGMacros, test once on BIG IDEAs (W2-T2).

Owner: Kospan Kamazhay.

Both datasets are scored on the Dexcom signal, with the features they share
(SHARED_WITH_BIG_IDEAS: macros, time, glucose and trend before the meal, HbA1c,
sex). The same reduced model is also scored leave-one-person-out inside
CGMacros, so the external number can be compared with the internal one.

    PYTHONPATH=src python -m glucoplan.body_response.external \
        --cgmacros data/raw/cgmacros --big-ideas data/raw/big_ideas
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from .big_ideas import load_big_ideas
from .data import load_cgmacros
from .evaluate import lopo_predict, make_xgb, per_person_r, score
from .features import SHARED_WITH_BIG_IDEAS, build_features, clean_meals
from .targets import compute_meal_responses


def build(cgm, meals, bio, sensor="dexcom"):
    return clean_meals(build_features(compute_meal_responses(cgm, meals, sensor=sensor), bio))


def external_test(train: pd.DataFrame, test: pd.DataFrame, target: str = "iauc") -> pd.DataFrame:
    feats = SHARED_WITH_BIG_IDEAS
    rows = []
    # internal: reduced model, leave-one-person-out inside CGMacros
    pred_in = lopo_predict(make_xgb(), train, feats, target)
    rows.append({"evaluation": "CGMacros, leave-one-person-out (reduced features)", "people": train["subject"].nunique(),
                 "meals": len(train), **score(train[target], pred_in),
                 "within-person r (median)": per_person_r(train, pred_in, target)})
    # external: fit on all CGMacros, predict BIG IDEAs once
    model = make_xgb().fit(train[feats].astype(float), train[target].astype(float))
    pred_ex = model.predict(test[feats].astype(float))
    rows.append({"evaluation": "BIG IDEAs, external (trained on CGMacros)", "people": test["subject"].nunique(),
                 "meals": len(test), **score(test[target], pred_ex),
                 "within-person r (median)": per_person_r(test.reset_index(drop=True), pred_ex, target)})
    # reference: carbs-only linear fit on CGMacros, applied to BIG IDEAs
    coef = np.polyfit(train["carbs"].astype(float), train[target].astype(float), 1)
    pred_c = np.polyval(coef, test["carbs"].astype(float))
    rows.append({"evaluation": "BIG IDEAs, carbs-only line from CGMacros", "people": test["subject"].nunique(),
                 "meals": len(test), **score(test[target], pred_c),
                 "within-person r (median)": per_person_r(test.reset_index(drop=True), pred_c, target)})
    return pd.DataFrame(rows).set_index("evaluation")


def main(argv=None):
    p = argparse.ArgumentParser(description="M3 external test on BIG IDEAs")
    p.add_argument("--cgmacros", default="data/raw/cgmacros")
    p.add_argument("--big-ideas", default="data/raw/big_ideas")
    p.add_argument("--target", choices=["iauc", "rise"], default="iauc")
    p.add_argument("--out", default="data/processed/m3")
    a = p.parse_args(argv)
    train = build(*load_cgmacros(a.cgmacros))
    test = build(*load_big_ideas(a.big_ideas))
    table = external_test(train, test, a.target)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    table.to_csv(out / f"external_{a.target}_dexcom.csv")
    print(table.round(3).to_string())


if __name__ == "__main__":
    main()
