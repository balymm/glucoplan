"""Leave-one-person-out evaluation of M3 and its baselines.

Task: [W1-T5]. Owner: Kospan Kamazhay.

Every model is trained on all people except one and tested on that person,
once per person. Predictions from all folds are pooled and then scored, so
the numbers are comparable with the CGMacros authors' correlation (r).
Imputation and scaling are fitted inside each fold, so nothing about the
test person leaks into training.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.stats import pearsonr
from sklearn.dummy import DummyRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LinearRegression, RidgeCV
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import LeaveOneGroupOut
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from xgboost import XGBRegressor

from .features import FEATURE_SETS

XGB_PARAMS = dict(
    n_estimators=300,
    max_depth=4,
    learning_rate=0.05,
    subsample=0.8,
    colsample_bytree=0.8,
    min_child_weight=3,
    reg_lambda=1.0,
    n_jobs=2,
    random_state=42,
)


def make_xgb(**overrides) -> XGBRegressor:
    return XGBRegressor(**{**XGB_PARAMS, **overrides})


def make_linear():
    return make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), LinearRegression())


def make_ridge():
    # plain least squares is unstable with ~26 correlated features (person features repeat
    # for every meal of a person), so the all-features linear baseline is regularised
    return make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), RidgeCV(alphas=np.logspace(-2, 3, 12)))


def baseline_models() -> dict[str, tuple[object, list[str]]]:
    """name -> (estimator, feature list). The order is the order in the results table."""
    return {
        "Mean (always predict average)": (DummyRegressor(strategy="mean"), ["carbs"]),
        "Linear Regression, carbs only": (make_linear(), ["carbs"]),
        "Ridge Regression, all features": (make_ridge(), FEATURE_SETS["all"]),
        "XGBoost, all features": (make_xgb(), FEATURE_SETS["all"]),
    }


def score(y_true, y_pred) -> dict[str, float]:
    y_true, y_pred = np.asarray(y_true, float), np.asarray(y_pred, float)
    r = pearsonr(y_true, y_pred)[0] if np.std(y_pred) > 0 else np.nan
    return {
        "r": r,
        "MAE": mean_absolute_error(y_true, y_pred),
        "RMSE": float(np.sqrt(mean_squared_error(y_true, y_pred))),
        "R2": r2_score(y_true, y_pred),
    }


def lopo_predict(model, df: pd.DataFrame, features: list[str], target: str) -> np.ndarray:
    """Out-of-fold predictions with one fold per person."""
    from sklearn.base import clone

    X = df[features].astype(float)
    y = df[target].astype(float).to_numpy()
    groups = df["subject"].to_numpy()
    pred = np.full(len(df), np.nan)
    for train, test in LeaveOneGroupOut().split(X, y, groups):
        est = clone(model)
        est.fit(X.iloc[train], y[train])
        pred[test] = est.predict(X.iloc[test])
    return pred


def per_person_r(df: pd.DataFrame, pred: np.ndarray, target: str, min_meals: int = 5) -> float:
    """Median within-person correlation: does the model rank one person's meals correctly?"""
    rs = []
    for _, idx in df.groupby("subject").indices.items():
        if len(idx) >= min_meals and np.ptp(pred[idx]) > 1e-9 and np.ptp(df[target].to_numpy()[idx]) > 1e-9:
            rs.append(pearsonr(df[target].to_numpy()[idx], pred[idx])[0])
    return float(np.median(rs)) if rs else np.nan


def compare_models(df: pd.DataFrame, target: str = "iauc", models: dict | None = None):
    """Return (results table, out-of-fold predictions per model)."""
    models = models or baseline_models()
    rows, preds = [], {}
    for name, (est, feats) in models.items():
        pred = lopo_predict(est, df, feats, target)
        preds[name] = pred
        row = {"model": name, **score(df[target], pred), "within-person r (median)": per_person_r(df, pred, target)}
        if isinstance(est, DummyRegressor):
            # the mean model's prediction only changes because the left-out person changes,
            # so its correlation is an artefact, not skill; report errors only
            row["r"] = row["within-person r (median)"] = np.nan
        rows.append(row)
    return pd.DataFrame(rows).set_index("model"), pd.DataFrame(preds, index=df.index)


def ablation(df: pd.DataFrame, target: str = "iauc") -> pd.DataFrame:
    """XGBoost with growing feature groups: how much does personalisation add?"""
    rows = []
    for name, feats in FEATURE_SETS.items():
        pred = lopo_predict(make_xgb(), df, feats, target)
        rows.append({"features": name, "n_features": len(feats), **score(df[target], pred)})
    return pd.DataFrame(rows).set_index("features")
