"""Freeze M1 on development data, explain it, then evaluate the test once."""
import argparse
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.base import clone
from sklearn.calibration import CalibratedClassifierCV
from sklearn.model_selection import GridSearchCV

from .baselines import choose_threshold, metrics
from .extended_features import FEATURE_SETS, OUT as EXTENDED, download_sources, normalize_features, search_for
from .prepare_data import ROOT
from .stage3 import digest, load_development
from .strong_models import ReleaseStratifiedCV, inner_folds

FINAL = ROOT / "data/processed/m1/final"


def tuned_estimator(features, train):
    search = search_for("logistic", features, train)
    # This splitter also works on calibration-training subsets because their
    # pandas indices retain the identity of the outer training rows.
    search.cv = ReleaseStratifiedCV(train.release)
    return search


def portable_model(model):
    """Discard search objects after fitting; keep just prediction pipelines."""
    if isinstance(model, GridSearchCV):
        return model.best_estimator_
    for component in model.calibrated_classifiers_:
        if isinstance(component.estimator, GridSearchCV):
            component.estimator = component.estimator.best_estimator_
    model.estimator = clone(model.calibrated_classifiers_[0].estimator)
    return model


def verify_freeze():
    path = FINAL / "freeze.json"
    freeze = json.loads(path.read_text())
    for item in freeze["models"].values():
        if digest(FINAL / item["file"]) != item["sha256"]:
            raise ValueError("Frozen model hash differs")
    if digest(ROOT / "data/processed/m1/stage3/split_assignments.csv") != freeze["split_sha256"]:
        raise ValueError("Frozen participant split differs")
    return freeze


def prepare():
    FINAL.mkdir(parents=True, exist_ok=True)
    if (FINAL / "freeze.json").exists():
        verify_freeze()
        print("Existing model freeze verified; no refitting.")
        return
    if (FINAL / "test_opened.json").exists():
        raise ValueError("Test has been opened; do not create a new freeze")
    dev = pd.read_csv(EXTENDED / "development_features.csv")
    base, _, _ = load_development()
    if not dev[["release", "SEQN", "elevated_hba1c", "validation_fold"]].equals(
            base[["release", "SEQN", "elevated_hba1c", "validation_fold"]]):
        raise ValueError("Development alignment changed")
    source_manifest = json.loads((EXTENDED / "manifest.json").read_text())
    for name, checksum in source_manifest["outputs"].items():
        if digest(EXTENDED / name) != checksum:
            raise ValueError(f"Extended snapshot changed: {name}")
    existing = pd.read_csv(EXTENDED / "oof_predictions.csv")
    y = dev.elevated_hba1c.to_numpy()
    oof = dev[["release", "SEQN", "elevated_hba1c", "validation_fold"]].copy()
    freeze = {"version": "m1-final-v1", "models": {}, "test_evaluated": False,
              "selection": "User authorized 13-feature Logistic Regression; compact Logistic Regression is the prespecified comparator.",
              "split_sha256": digest(ROOT / "data/processed/m1/stage3/split_assignments.csv"),
              "extended_development_sha256": digest(EXTENDED / "development_features.csv"),
              "extended_sources_sha256": digest(Path(__file__).with_name("extended_sources.json")),
              "stage2_manifest_sha256": digest(ROOT / "data/processed/m1/manifest.json")}
    calibration_rows = []
    for variant in ["extended", "compact"]:
        features = FEATURE_SETS[variant]
        raw = existing[variant + "__logistic"].to_numpy()
        sigmoid = np.full(len(dev), np.nan)
        for fold in range(5):
            valid = dev.validation_fold.eq(fold)
            train = dev.loc[~valid].reset_index(drop=True)
            calibrated = CalibratedClassifierCV(tuned_estimator(features, train), method="sigmoid", cv=inner_folds(train))
            calibrated.fit(train[features], train.elevated_hba1c)
            sigmoid[valid] = calibrated.predict_proba(dev.loc[valid, features])[:, 1]
        raw_metrics, cal_metrics = metrics(y, raw, .5), metrics(y, sigmoid, .5)
        use_sigmoid = cal_metrics["brier"] < raw_metrics["brier"] and cal_metrics["average_precision"] >= raw_metrics["average_precision"] - .01
        selected = sigmoid if use_sigmoid else raw
        threshold = choose_threshold(y, selected)
        for label, score in [("raw", raw), ("sigmoid", sigmoid)]:
            oof[variant + "__" + label] = score
            calibration_rows.append({"variant": variant, "calibration": label, **metrics(y, score, .5)})
        estimator = tuned_estimator(features, dev)
        if use_sigmoid:
            estimator = CalibratedClassifierCV(estimator, method="sigmoid", cv=inner_folds(dev))
        estimator.fit(dev[features], y)
        model = portable_model(estimator)
        filename = variant + ".joblib"
        joblib.dump(model, FINAL / filename)
        freeze["models"][variant] = {"file": filename, "sha256": digest(FINAL / filename), "features": features,
            "threshold": threshold, "calibration": "sigmoid" if use_sigmoid else "raw",
            "ranges": {c: [float(dev[c].min()), float(dev[c].max())] for c in features if c not in ["sex_nhanes", "hypertension_history", "cigarette_status"]}}
        print(variant, freeze["models"][variant]["calibration"], "threshold", threshold, flush=True)
    oof.to_csv(FINAL / "development_oof.csv", index=False)
    pd.DataFrame(calibration_rows).to_csv(FINAL / "development_calibration.csv", index=False)
    freeze["development_oof_sha256"] = digest(FINAL / "development_oof.csv")
    (FINAL / "freeze.json").write_text(json.dumps(freeze, indent=2) + "\n")


def explain():
    import shap
    freeze = verify_freeze()
    dev = pd.read_csv(EXTENDED / "development_features.csv")
    item = freeze["models"]["extended"]
    model = joblib.load(FINAL / item["file"])
    features = item["features"]
    background = dev[features].sample(20, random_state=42)
    sample = dev[features].sample(40, random_state=43)
    def predict(values):
        return model.predict_proba(pd.DataFrame(values, columns=features))[:, 1]
    masker = shap.maskers.Independent(background, max_samples=20)
    explainer = shap.PermutationExplainer(predict, masker, seed=42)
    explanation = explainer(sample, max_evals=3 * (2 * len(features) + 1))
    reconstructed = explanation.base_values + explanation.values.sum(axis=1)
    np.testing.assert_allclose(reconstructed, predict(sample), atol=1e-6)
    pd.DataFrame({"feature": features, "mean_absolute_shap_probability": np.abs(explanation.values).mean(axis=0)}).sort_values(
        "mean_absolute_shap_probability", ascending=False).to_csv(FINAL / "development_shap_global.csv", index=False)
    # Preserve row keys in ignored data only. No real profile is shown by the API.
    values = pd.DataFrame(explanation.values, columns=features)
    values.insert(0, "SEQN", dev.loc[sample.index, "SEQN"].to_numpy())
    values.insert(0, "release", dev.loc[sample.index, "release"].to_numpy())
    values.to_csv(FINAL / "development_shap_local.csv", index=False)
    print("Final probability SHAP verified on 40 development profiles.")


def test_features():
    data = ROOT / "data/processed/m1"
    targets = pd.read_csv(data / "targets.csv")
    profile = pd.read_csv(data / "features.csv")
    assignments = pd.read_csv(data / "stage3/split_assignments.csv")
    test_keys = assignments.loc[assignments.partition.eq("test"), ["release", "SEQN"]]
    cohort = pd.concat([targets, profile], axis=1).merge(test_keys, on=["release", "SEQN"], validate="one_to_one")
    frames = download_sources(False)
    parts = []
    for release, group in cohort.groupby("release", sort=False):
        merged = group.copy()
        for component in ["BPQ", "SMQ", "PAQ", "DR1TOT"]:
            merged = merged.merge(frames[(release, component)], on="SEQN", how="left", validate="one_to_one")
        parts.append(pd.concat([merged[cohort.columns], normalize_features(merged)], axis=1))
    return pd.concat(parts, ignore_index=True)


def evaluate():
    freeze = verify_freeze()
    ledger = FINAL / "test_opened.json"
    cached = FINAL / "test_predictions.csv"
    freeze_hash = digest(FINAL / "freeze.json")
    if ledger.exists():
        record = json.loads(ledger.read_text())
        if record["freeze_sha256"] != freeze_hash:
            raise ValueError("Frozen recipe changed after test access")
        if not cached.exists():
            raise ValueError("Test ledger incomplete: investigate; do not refit")
        if record.get("predictions_sha256") and digest(cached) != record["predictions_sha256"]:
            raise ValueError("Cached test predictions changed")
        print("Using cached final test predictions; no new model evaluation.")
        predictions = pd.read_csv(cached)
    else:
        if digest(Path(__file__).with_name("extended_sources.json")) != freeze["extended_sources_sha256"]:
            raise ValueError("Frozen extended sources changed")
        if digest(ROOT / "data/processed/m1/manifest.json") != freeze["stage2_manifest_sha256"]:
            raise ValueError("Frozen Stage 2 manifest changed")
        with ledger.open("x") as handle:
            json.dump({"freeze_sha256": freeze_hash, "status": "started"}, handle)
        test = test_features()
        predictions = test[["release", "SEQN", "elevated_hba1c"]].copy()
        for variant, item in freeze["models"].items():
            model = joblib.load(FINAL / item["file"])
            predictions[variant] = model.predict_proba(test[item["features"]])[:, 1]
        predictions.to_csv(cached, index=False)
    record = {"freeze_sha256": freeze_hash, "predictions_sha256": digest(cached), "status": "complete"}
    ledger.write_text(json.dumps(record, indent=2) + "\n")
    rows = []
    for variant, item in freeze["models"].items():
        for mode, threshold in [("frozen", item["threshold"]), ("fixed_0.5", .5)]:
            rows.append({"variant": variant, "mode": mode, "threshold": threshold,
                         **metrics(predictions.elevated_hba1c, predictions[variant], threshold)})
    pd.DataFrame(rows).to_csv(FINAL / "test_metrics.csv", index=False)
    print(pd.DataFrame(rows).to_string(index=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["prepare", "explain", "evaluate"])
    action = parser.parse_args().action
    {"prepare": prepare, "explain": explain, "evaluate": evaluate}[action]()
