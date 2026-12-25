"""Development-only comparison of compact, questionnaire, and dietary inputs."""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import requests
from sklearn.base import clone
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GridSearchCV
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import FunctionTransformer, OneHotEncoder, StandardScaler

try:
    from .prepare_data import ROOT, PREDICTORS, read_xpt, sha256
    from .stage3 import load_development, digest
    from .strong_models import candidates, inner_folds
    from .baselines import metrics, choose_threshold
except ImportError:
    from prepare_data import ROOT, PREDICTORS, read_xpt, sha256
    from stage3 import load_development, digest
    from strong_models import candidates, inner_folds
    from baselines import metrics, choose_threshold

DIET = {"daily_kcal": "DR1TKCAL", "daily_carbs_g": "DR1TCARB", "daily_protein_g": "DR1TPROT",
        "daily_fat_g": "DR1TTFAT", "daily_fibre_g": "DR1TFIBE", "daily_sugars_g": "DR1TSUGR"}
QUESTIONNAIRE = ["hypertension_history", "cigarette_status", "sitting_minutes_day"]
FEATURE_SETS = {"compact": PREDICTORS, "questionnaire": PREDICTORS + QUESTIONNAIRE,
                "extended": PREDICTORS + QUESTIONNAIRE + list(DIET)}
CATEGORICAL = ["sex_nhanes", "hypertension_history", "cigarette_status"]
LOCK = Path(__file__).with_name("extended_sources.json")
RAW = ROOT / "data/raw/nhanes_m1_extended"
OUT = ROOT / "data/processed/m1/extended"


def source_specs():
    for release, year, prefix, suffix in [("2017_march_2020", "2017", "P_", ""),
                                         ("2021_2023", "2021", "", "_L")]:
        columns = {"BPQ": ["SEQN", "BPQ020"], "SMQ": ["SEQN", "SMQ020", "SMQ040"],
                   "PAQ": ["SEQN", "PAD680"],
                   "DR1TOT": ["SEQN", "DR1DRSTZ", *DIET.values(),
                              "WTDRD1PP" if year == "2017" else "WTDRD1"]}
        for component, fields in columns.items():
            stem = prefix + component + suffix
            base = f"https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/{year}/DataFiles/{stem}"
            yield {"release": release, "component": component, "filename": stem + ".xpt",
                   "url": base + ".xpt", "codebook_url": base + ".htm", "required_columns": fields}


def download_sources(download=False):
    """First download records a snapshot; later downloads must match its hashes."""
    locked = json.loads(LOCK.read_text()) if LOCK.exists() else {"sources": []}
    pins = {s["filename"]: s for s in locked["sources"]}
    records, frames = [], {}
    RAW.mkdir(parents=True, exist_ok=True)
    for spec in source_specs():
        path = RAW / spec["filename"]
        pin = pins.get(spec["filename"])
        if not path.exists():
            if not download:
                raise FileNotFoundError(f"Missing {path}; run --download")
            print("Downloading", spec["filename"], flush=True)
            response = requests.get(spec["url"], timeout=(15, 90))
            response.raise_for_status()
            content = response.content
            read_xpt(content, spec["required_columns"], spec["filename"])
            if pin and sha256(content) != pin["sha256"]:
                raise ValueError("Official source differs from pinned snapshot")
            path.write_bytes(content)
        content = path.read_bytes()
        if pin and sha256(content) != pin["sha256"]:
            raise ValueError(f"Changed source: {spec['filename']}")
        frame = read_xpt(content, spec["required_columns"], spec["filename"])
        frame["SEQN"] = frame.SEQN.astype("int64")
        records.append(pin or {**spec, "sha256": sha256(content), "rows": len(frame), "bytes": len(content),
                               "retrieved_at_utc": datetime.now(timezone.utc).isoformat()})
        frames[(spec["release"], spec["component"])] = frame[spec["required_columns"]]
    if not LOCK.exists():
        LOCK.write_text(json.dumps({"sources": records}, indent=2) + "\n")
    return frames


def normalize_features(frame):
    result = pd.DataFrame(index=frame.index)
    result["hypertension_history"] = frame.BPQ020.map({1: 1., 2: 0.})
    result["cigarette_status"] = np.nan
    result.loc[frame.SMQ020.eq(2), "cigarette_status"] = 0  # fewer than 100 lifetime cigarettes
    result.loc[frame.SMQ020.eq(1) & frame.SMQ040.eq(3), "cigarette_status"] = 1  # former
    result.loc[frame.SMQ020.eq(1) & frame.SMQ040.isin([1, 2]), "cigarette_status"] = 2  # current
    result["sitting_minutes_day"] = frame.PAD680.where(frame.PAD680.between(0, 1439))
    for name, field in DIET.items():
        values = frame[field]
        result[name] = values.where(frame.DR1DRSTZ.eq(1) & np.isfinite(values) & values.ge(0))
    return result


def build_development(frames):
    dev, _, _ = load_development()
    parts, joins, audits = [], [], []
    for release, cohort in dev.groupby("release", sort=False):
        merged = cohort.copy()
        for component in ["BPQ", "SMQ", "PAQ", "DR1TOT"]:
            source = frames[(release, component)]
            matched = int(merged.SEQN.isin(source.SEQN).sum())
            joins.append({"release": release, "component": component, "development_rows": len(merged),
                          "matched": matched, "unmatched": len(merged) - matched})
            merged = merged.merge(source, on="SEQN", how="left", validate="one_to_one")
        normalized = normalize_features(merged)
        audit_columns = ["release", "SEQN", "BPQ020", "SMQ020", "SMQ040", "PAD680", "DR1DRSTZ",
                         *DIET.values(), "WTDRD1PP" if release == "2017_march_2020" else "WTDRD1"]
        audits.append(merged[audit_columns])
        parts.append(pd.concat([merged[dev.columns], normalized], axis=1))
    extended = pd.concat(parts, ignore_index=True)
    extended = dev[["release", "SEQN"]].merge(extended, on=["release", "SEQN"], validate="one_to_one")
    if not extended[["release", "SEQN"]].equals(dev[["release", "SEQN"]]):
        raise ValueError("Development keys changed")
    return extended, pd.DataFrame(joins), pd.concat(audits, ignore_index=True)


def category_strings(values):
    return values.astype(int).astype(str)


def preprocessing(features, model):
    cats = [c for c in features if c in CATEGORICAL]
    nums = [c for c in features if c not in cats]
    numeric = [("impute", SimpleImputer(strategy="median", add_indicator=True, keep_empty_features=True))]
    if model == "logistic":
        numeric.append(("scale", StandardScaler()))
    categorical = [("impute", SimpleImputer(strategy="constant", fill_value=-1, keep_empty_features=True))]
    categorical.append(("encode", FunctionTransformer(category_strings, feature_names_out="one-to-one"))
                       if model == "catboost" else
                       ("encode", OneHotEncoder(handle_unknown="ignore", sparse_output=False)))
    return ColumnTransformer([("numeric", Pipeline(numeric), nums),
                              ("categorical", Pipeline(categorical), cats)],
                              verbose_feature_names_out=False).set_output(transform="pandas")


def search_for(name, features, train):
    if name == "logistic":
        estimator = LogisticRegression(max_iter=3000, random_state=42)
        grid = [{"C": [.1]}, {"C": [1.]}, {"C": [10.]}]
    else:
        estimator, grid = candidates()[name]
        if name == "catboost":
            estimator.set_params(cat_features=[c for c in features if c in CATEGORICAL])
    pipeline = Pipeline([("preprocess", preprocessing(features, name)), ("model", estimator)])
    params = [{"model__" + k: v for k, v in item.items()} for item in grid]
    return GridSearchCV(pipeline, params, scoring="average_precision", cv=inner_folds(train),
                        n_jobs=1, refit=True, error_score="raise")


def run(download=False, prepare_only=False):
    frames = download_sources(download)
    dev, joins, audit = build_development(frames)
    OUT.mkdir(parents=True, exist_ok=True)
    dev.to_csv(OUT / "development_features.csv", index=False)
    joins.to_csv(OUT / "join_audit.csv", index=False)
    audit.to_csv(OUT / "source_audit.csv", index=False)
    missing = dev.groupby("release")[FEATURE_SETS["extended"]].agg(lambda s: s.isna().mean()).T
    missing.to_csv(OUT / "development_missingness.csv")
    if prepare_only:
        print(f"Prepared {len(dev)} development participants and 13 raw features", flush=True)
        return
    prediction = dev[["release", "SEQN", "elevated_hba1c", "validation_fold"]].copy()
    results, folds, settings = [], [], []
    for feature_set, features in FEATURE_SETS.items():
        for name in ["logistic", *candidates()]:
            column = feature_set + "__" + name
            prediction[column] = np.nan
            for fold in range(5):
                valid = dev.validation_fold.eq(fold)
                train = dev.loc[~valid].reset_index(drop=True)
                search = search_for(name, features, train)
                search.fit(train[features], train.elevated_hba1c)
                scores = search.predict_proba(dev.loc[valid, features])[:, 1]
                prediction.loc[valid, column] = scores
                folds.append({"feature_set": feature_set, "model": name, "fold": fold,
                              **metrics(dev.loc[valid, "elevated_hba1c"], scores, .5)})
                settings.append({"feature_set": feature_set, "model": name, "fold": fold,
                                 "params": search.best_params_, "inner_ap": float(search.best_score_)})
            scores = prediction[column].to_numpy()
            threshold = choose_threshold(dev.elevated_hba1c, scores)
            for mode, cutoff in [("oof_selected", threshold), ("fixed_0.5", .5)]:
                results.append({"feature_set": feature_set, "model": name, "mode": mode,
                                "threshold": cutoff, **metrics(dev.elevated_hba1c, scores, cutoff)})
            prediction.to_csv(OUT / "oof_predictions.csv", index=False)
            pd.DataFrame(results).to_csv(OUT / "metrics.csv", index=False)
            pd.DataFrame(folds).to_csv(OUT / "fold_metrics.csv", index=False)
            (OUT / "parameters.json").write_text(json.dumps(settings, indent=2))
            print(f"{feature_set}: {name} complete", flush=True)
    manifest = {"feature_sets": FEATURE_SETS, "source_lock_sha256": digest(LOCK),
                "code_sha256": digest(Path(__file__)), "development_rows": len(dev), "test_evaluated": False,
                "split_sha256": digest(ROOT / "data/processed/m1/stage3/split_assignments.csv"),
                "outputs": {p.name: digest(p) for p in OUT.glob("*.csv")}}
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--prepare-only", action="store_true")
    args = parser.parse_args()
    run(args.download, args.prepare_only)
