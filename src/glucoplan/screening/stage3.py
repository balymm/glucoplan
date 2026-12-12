"""Freeze participant partitions and load development-only data for M1 EDA."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import sklearn
from sklearn.compose import ColumnTransformer
from sklearn.model_selection import StratifiedKFold, train_test_split
from sklearn.preprocessing import OneHotEncoder, StandardScaler

try:
    from .prepare_data import PREDICTORS, ROOT
except ImportError:  # Direct script execution from the repository root.
    from prepare_data import PREDICTORS, ROOT

CONFIG_PATH = Path(__file__).with_name("evaluation_config.json")
KEYS = ["release", "SEQN"]


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def assign_partitions(targets, config):
    """Deterministic, row-order-independent person split and development folds."""
    if targets.duplicated(KEYS).any():
        raise ValueError("Participant keys must be unique")
    if not targets.elevated_hba1c.isin([0, 1]).all():
        raise ValueError("Targets must be binary")
    ordered = targets.sort_values(KEYS).reset_index(drop=True)
    strata = ordered.release.astype(str) + ":" + ordered.elevated_hba1c.astype(str)
    development, test = train_test_split(
        np.arange(len(ordered)), test_size=config["test_fraction"],
        stratify=strata, random_state=config["random_seed"],
    )
    result = ordered[KEYS].copy()
    result["partition"] = "development"
    result.loc[test, "partition"] = "test"
    result["validation_fold"] = -1
    splitter = StratifiedKFold(n_splits=config["development_folds"], shuffle=True,
                              random_state=config["random_seed"])
    for fold, (_, validation) in enumerate(splitter.split(development, strata.iloc[development])):
        result.loc[development[validation], "validation_fold"] = fold
    return result


def validate_partitions(assignments, targets, config):
    if assignments.duplicated(KEYS).any():
        raise ValueError("Duplicate partition keys")
    keys = targets[KEYS].merge(assignments, on=KEYS, validate="one_to_one", how="outer", indicator=True)
    if not keys._merge.eq("both").all():
        raise ValueError("Partition keys differ from cohort")
    if not assignments.partition.isin(["development", "test"]).all():
        raise ValueError("Unknown partition")
    dev = assignments.partition.eq("development")
    if not assignments.loc[~dev, "validation_fold"].eq(-1).all():
        raise ValueError("Test participants must never enter validation folds")
    if not assignments.loc[dev, "validation_fold"].isin(range(config["development_folds"])).all():
        raise ValueError("Invalid development fold")


def freeze_split(data_dir=ROOT / "data/processed/m1"):
    """Fail rather than silently change an existing split or its input snapshot."""
    data_dir = Path(data_dir)
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    source_manifest = json.loads((data_dir / "manifest.json").read_text())
    if source_manifest["contract_version"] != config["contract_version"]:
        raise ValueError("Contract versions differ")
    for name, meta in source_manifest["outputs"].items():
        if digest(data_dir / name) != meta["sha256"]:
            raise ValueError(f"Stage 2 output changed: {name}")
    targets = pd.read_csv(data_dir / "targets.csv")
    assignments = assign_partitions(targets, config)
    validate_partitions(assignments, targets, config)
    folder = data_dir / "stage3"
    folder.mkdir(parents=True, exist_ok=True)
    path, lock_path = folder / "split_assignments.csv", folder / "split_manifest.json"
    signature = {
        "config_sha256": digest(CONFIG_PATH), "config": config,
        "source_outputs": source_manifest["outputs"], "sklearn_version": sklearn.__version__,
    }
    content = assignments.to_csv(index=False, lineterminator="\n").encode("utf-8")
    signature["assignments_sha256"] = hashlib.sha256(content).hexdigest()
    if path.exists() or lock_path.exists():
        if not path.exists() or not lock_path.exists():
            raise ValueError("Incomplete split lock; investigate before recreating")
        if path.read_bytes() != content or json.loads(lock_path.read_text()) != signature:
            raise ValueError("Frozen split or inputs changed; do not regenerate silently")
    else:
        path.write_bytes(content)
        lock_path.write_text(json.dumps(signature, indent=2) + "\n", encoding="utf-8")
    return assignments


def load_development(data_dir=ROOT / "data/processed/m1"):
    """Filter by the locked partition before producing EDA data or statistics."""
    data_dir = Path(data_dir)
    assignments = freeze_split(data_dir)
    targets = pd.read_csv(data_dir / "targets.csv")
    features = pd.read_csv(data_dir / "features.csv")
    if list(features) != PREDICTORS or len(features) != len(targets):
        raise ValueError("Unexpected feature schema or target alignment")
    joined = pd.concat([targets, features], axis=1).merge(assignments, on=KEYS, validate="one_to_one")
    development = joined.loc[joined.partition.eq("development")].reset_index(drop=True)
    audit = pd.read_csv(data_dir / "cohort_audit.csv")
    # Test keys are removed before creating any EDA audit population.
    test_keys = assignments.loc[assignments.partition.eq("test"), KEYS]
    non_test_audit = audit.merge(test_keys.assign(is_test=True), on=KEYS, how="left", validate="one_to_one")
    non_test_audit = non_test_audit.loc[non_test_audit.is_test.isna()].drop(columns="is_test")
    return development, non_test_audit, assignments


def make_preprocessor(scale=True):
    """Fit this only inside a model Pipeline on each training fold."""
    numeric = ["age_topcoded", "bmi", "waist_cm"]
    return ColumnTransformer([
        ("numeric", StandardScaler() if scale else "passthrough", numeric),
        ("sex", OneHotEncoder(categories=[[1, 2]], handle_unknown="error",
                              sparse_output=False), ["sex_nhanes"]),
    ], remainder="drop")


def summarize_development(development, non_test_audit, output_dir):
    """Aggregate-only outputs; no test distributions or participant listings."""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    summaries = {}
    summaries["development_summary.csv"] = development[PREDICTORS].describe(
        percentiles=[0.01, 0.25, 0.5, 0.75, 0.99]).T
    summaries["development_groups.csv"] = development.groupby(
        ["release", "sex_nhanes"], observed=True).elevated_hba1c.agg(["count", "sum", "mean"])
    summaries["development_folds.csv"] = development.groupby(
        ["validation_fold", "release", "elevated_hba1c"]).size().rename("count")
    summaries["development_correlations.csv"] = development[PREDICTORS].corr(method="spearman")
    adults = non_test_audit.loc[~non_test_audit.exclude_exam_age_sex].copy()
    adults["selection_group"] = np.where(adults.included, "included_development", "excluded_adults")
    summaries["non_test_selection.csv"] = adults.groupby(
        ["release", "selection_group"]).agg(
            count=("SEQN", "size"), mean_age=("RIDAGEYR", "mean"),
            female_fraction=("RIAGENDR", lambda s: s.eq(2).mean()),
            missing_hba1c=("LBXGH", lambda s: s.isna().mean()),
            missing_waist=("BMXWAIST", lambda s: s.isna().mean()))
    for name, summary in summaries.items():
        summary.to_csv(output_dir / name, lineterminator="\n")
    return summaries


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data/processed/m1")
    args = parser.parse_args()
    dev, audit, split = load_development(args.data_dir)
    summarize_development(dev, audit, args.data_dir / "stage3")
    print(json.dumps({"development_rows": len(dev), "reserved_test_rows": int(split.partition.eq("test").sum()),
                      "development_positive": int(dev.elevated_hba1c.sum()),
                      "development_folds": sorted(dev.validation_fold.unique().tolist())}, indent=2))
