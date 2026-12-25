"""Stage 5: small nested searches on development data; no test evaluation."""
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from catboost import CatBoostClassifier
from lightgbm import LGBMClassifier
from xgboost import XGBClassifier
from sklearn.base import clone
from sklearn.calibration import CalibratedClassifierCV
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score
from sklearn.model_selection import GridSearchCV, StratifiedKFold
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from imblearn.over_sampling import SMOTENC
from imblearn.pipeline import Pipeline

try:
    from .stage3 import load_development, CONFIG_PATH, digest
    from .prepare_data import ROOT, PREDICTORS
    from .baselines import metrics, choose_threshold
except ImportError:
    from stage3 import load_development, CONFIG_PATH, digest
    from prepare_data import ROOT, PREDICTORS
    from baselines import metrics, choose_threshold

SEED = 42


class CompatibleCatBoost(CatBoostClassifier):
    """CatBoost copies categorical lists; sklearn's default clone rejects that."""
    def __sklearn_clone__(self):
        return type(self)(**self.get_params(deep=True))


class ReleaseStratifiedCV:
    """Look up release by row index inside calibration's training subsets."""
    def __init__(self, releases):
        self.releases = releases

    def get_n_splits(self, X=None, y=None, groups=None):
        return 3

    def split(self, X, y, groups=None):
        strata = self.releases.loc[X.index].astype(str).to_numpy() + ":" + np.asarray(y).astype(str)
        yield from StratifiedKFold(3, shuffle=True, random_state=SEED).split(X, strata)


def candidates():
    # Three settings per family, three inner folds, five fixed outer folds.
    return {
        "random_forest": (RandomForestClassifier(n_estimators=150, random_state=SEED, n_jobs=2),
            [{"max_depth": [5], "min_samples_leaf": [20]},
             {"max_depth": [10], "min_samples_leaf": [20]},
             {"max_depth": [5], "min_samples_leaf": [20], "class_weight": ["balanced"]}]),
        "lightgbm": (LGBMClassifier(n_estimators=150, learning_rate=.05, verbosity=-1,
                                    random_state=SEED, n_jobs=2, deterministic=True, force_col_wise=True),
            [{"num_leaves": [7], "min_child_samples": [40]},
             {"num_leaves": [15], "min_child_samples": [40]},
             {"num_leaves": [7], "min_child_samples": [40], "class_weight": ["balanced"]}]),
        "xgboost": (XGBClassifier(n_estimators=150, learning_rate=.05, tree_method="hist",
                                   eval_metric="logloss", random_state=SEED, n_jobs=2),
            [{"max_depth": [2], "min_child_weight": [10]},
             {"max_depth": [4], "min_child_weight": [10]},
             {"max_depth": [2], "min_child_weight": [10], "scale_pos_weight": [2.0]}]),
        "catboost": (CompatibleCatBoost(iterations=150, learning_rate=.05, verbose=False,
                     random_seed=SEED, thread_count=2, allow_writing_files=False, cat_features=["sex_nhanes"]),
            [{"depth": [3], "l2_leaf_reg": [5]},
             {"depth": [5], "l2_leaf_reg": [5]},
             {"depth": [3], "l2_leaf_reg": [5], "auto_class_weights": ["Balanced"]}]),
    }


def inner_folds(frame):
    strata = frame.release.astype(str) + ":" + frame.elevated_hba1c.astype(str)
    return list(StratifiedKFold(3, shuffle=True, random_state=SEED).split(frame, strata))


def search_fit(name, train):
    estimator, grid = candidates()[name]
    search = GridSearchCV(estimator, grid, scoring="average_precision", cv=inner_folds(train),
                          n_jobs=1, error_score="raise", refit=True)
    search.fit(train[PREDICTORS], train.elevated_hba1c)
    return search


def smote_logistic():
    # Scale within training only, preserve sex as one categorical column during
    # synthesis, then one-hot encode it. Validation rows are never resampled.
    scale = ColumnTransformer([("numeric", StandardScaler(), ["age_topcoded", "bmi", "waist_cm"]),
                               ("sex", "passthrough", ["sex_nhanes"])])
    encode = ColumnTransformer([("numeric", "passthrough", [0, 1, 2]),
                                ("sex", OneHotEncoder(categories=[[1, 2]], sparse_output=False), [3])])
    return Pipeline([("scale", scale), ("smote", SMOTENC(categorical_features=[3], random_state=SEED)),
                     ("encode", encode), ("model", LogisticRegression(C=1, max_iter=2000, random_state=SEED))])


def rank_choice(fold_metrics):
    means = fold_metrics.groupby("model").average_precision.mean()
    best = means.max()
    # Extends the frozen simplicity rule to newly requested families.
    for name in ["logistic", "random_forest", "xgboost", "lightgbm", "catboost", "logistic_smote"]:
        if name in means and means[name] >= best - .01:
            return name
    raise ValueError("No selectable model")


def run():
    dev, audit, _ = load_development()
    dev["sex_nhanes"] = dev.sex_nhanes.astype(int)
    out = ROOT / "data/processed/m1/stage5"
    out.mkdir(parents=True, exist_ok=True)
    x, y = dev[PREDICTORS], dev.elevated_hba1c.to_numpy()
    oof = dev[["release", "SEQN", "elevated_hba1c", "validation_fold"]].copy()
    folds, settings = [], []
    for name in [*candidates(), "logistic_smote"]:
        oof[name] = np.nan
        for fold in range(5):
            valid = dev.validation_fold.eq(fold)
            train = dev.loc[~valid].reset_index(drop=True)
            if name == "logistic_smote":
                fitted = smote_logistic().fit(train[PREDICTORS], train.elevated_hba1c)
            else:
                search = search_fit(name, train)
                fitted = search.best_estimator_
                settings.append({"model": name, "fold": fold, "best_params": search.best_params_,
                                 "inner_average_precision": float(search.best_score_)})
            scores = fitted.predict_proba(x.loc[valid])[:, 1]
            oof.loc[valid, name] = scores
            folds.append({"model": name, "fold": fold, **metrics(y[valid], scores, .5)})
            print(f"{name}: outer fold {fold + 1}/5 complete", flush=True)
        oof.to_csv(out / "oof_predictions.csv", index=False)
        (out / "best_parameters.json").write_text(json.dumps(settings, indent=2))
    baseline = pd.read_csv(ROOT / "data/processed/m1/stage4/oof_predictions.csv")
    if not baseline[["release", "SEQN"]].equals(oof[["release", "SEQN"]]):
        raise ValueError("Baseline participant alignment differs")
    oof["logistic"] = baseline.logistic
    baseline_folds = pd.read_csv(ROOT / "data/processed/m1/stage4/fold_metrics.csv")
    fold_table = pd.concat([pd.DataFrame(folds), baseline_folds[baseline_folds.model.eq("logistic")]], ignore_index=True)
    chosen = rank_choice(fold_table)
    print("Simplicity-rule selection:", chosen, flush=True)

    # Calibration experiment: repeat tuning within each calibration-training
    # subset. Neither tuning nor calibration sees the outer validation labels.
    calibrated = np.full(len(dev), np.nan)
    for fold in range(5):
        valid = dev.validation_fold.eq(fold)
        train = dev.loc[~valid].reset_index(drop=True)
        if chosen == "logistic":
            try:
                from .stage3 import make_preprocessor
            except ImportError:
                from stage3 import make_preprocessor
            base = Pipeline([("preprocess", make_preprocessor()), ("model", LogisticRegression(C=1, max_iter=2000))])
        elif chosen == "logistic_smote":
            base = smote_logistic()
        else:
            estimator, grid = candidates()[chosen]
            base = GridSearchCV(estimator, grid, scoring="average_precision", cv=ReleaseStratifiedCV(train.release),
                                n_jobs=1, error_score="raise", refit=True)
        model = CalibratedClassifierCV(base, method="sigmoid", cv=inner_folds(train))
        model.fit(train[PREDICTORS], train.elevated_hba1c)
        calibrated[valid] = model.predict_proba(x.loc[valid])[:, 1]
    calibrated_name = chosen + "_sigmoid"
    oof[calibrated_name] = calibrated
    results, reliability = [], []
    for name in [*candidates(), "logistic_smote", "logistic", calibrated_name]:
        score = oof[name].to_numpy()
        threshold = choose_threshold(y, score)
        for mode, cutoff in [("oof_selected", threshold), ("fixed_0.5", .5)]:
            results.append({"model": name, "mode": mode, "threshold": cutoff, **metrics(y, score, cutoff)})
        for b in range(10):
            group = np.minimum((score * 10).astype(int), 9) == b
            if group.any():
                reliability.append({"model": name, "bin": b, "n": int(group.sum()),
                    "mean_prediction": float(score[group].mean()), "observed_fraction": float(y[group].mean())})
    # Calibration is a prespecified optional improvement: use it only if its
    # Brier score improves without >0.01 loss of pooled OOF average precision.
    result_table = pd.DataFrame(results)
    selected = result_table[result_table['mode'].eq("oof_selected")].set_index("model")
    use_calibration = (selected.loc[calibrated_name, "brier"] < selected.loc[chosen, "brier"]
                       and selected.loc[calibrated_name, "average_precision"] >= selected.loc[chosen, "average_precision"] - .01)
    final_name = calibrated_name if use_calibration else chosen
    final_threshold = float(selected.loc[final_name, "threshold"])
    oof.to_csv(out / "oof_predictions.csv", index=False)
    result_table.to_csv(out / "metrics.csv", index=False)
    fold_table.to_csv(out / "fold_metrics.csv", index=False)
    pd.DataFrame(reliability).to_csv(out / "reliability.csv", index=False)

    # Freeze the final recipe on development only. Test evaluation is Stage 6.
    if chosen == "logistic":
        final_estimator = clone(base)
    elif chosen == "logistic_smote":
        final_estimator = smote_logistic()
    else:
        final_estimator = search_fit(chosen, dev).best_estimator_
    if use_calibration:
        # Same tuning/calibration procedure as the outer-fold experiment.
        if chosen not in ["logistic", "logistic_smote"]:
            estimator, grid = candidates()[chosen]
            base = GridSearchCV(estimator, grid, scoring="average_precision", cv=ReleaseStratifiedCV(dev.release),
                                n_jobs=1, error_score="raise", refit=True)
        final_estimator = CalibratedClassifierCV(clone(base), method="sigmoid", cv=inner_folds(dev))
    final_estimator.fit(x, y)
    joblib.dump(final_estimator, out / "selected_model.joblib")
    recipe = {"selected_family": chosen, "selected_prediction": final_name, "calibrated": bool(use_calibration),
              "threshold": final_threshold, "features": PREDICTORS, "seed": SEED,
              "numeric_training_ranges": {c: [float(x[c].min()), float(x[c].max())] for c in ["age_topcoded", "bmi", "waist_cm"]},
              "test_evaluated": False, "config_sha256": digest(CONFIG_PATH),
              "split_sha256": digest(ROOT / "data/processed/m1/stage3/split_assignments.csv"),
              "code_sha256": digest(Path(__file__))}
    (out / "selection.json").write_text(json.dumps(recipe, indent=2) + "\n")
    print(selected.to_string(), flush=True)
    return out


if __name__ == "__main__":
    # Import by package name so serialized custom estimators can be reloaded
    # from another Python process, rather than referring to __main__.
    import sys
    sys.path.insert(0, str(ROOT / "src"))
    from glucoplan.screening.strong_models import run as run_stage5
    run_stage5()
