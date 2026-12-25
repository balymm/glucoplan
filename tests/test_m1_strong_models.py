import numpy as np
import pandas as pd
import pytest
from sklearn.base import clone
pytest.importorskip("catboost", reason="Stage 5 tests require requirements-models.txt")
pytest.importorskip("lightgbm")
pytest.importorskip("imblearn")
from src.glucoplan.screening.strong_models import (
    ReleaseStratifiedCV, candidates, rank_choice, smote_logistic,
)


def sample():
    rng = np.random.default_rng(42)
    x = pd.DataFrame({"age_topcoded": rng.integers(20, 80, 120),
                      "sex_nhanes": rng.integers(1, 3, 120),
                      "bmi": rng.uniform(20, 40, 120), "waist_cm": rng.uniform(70, 120, 120)})
    return x, np.array([0] * 80 + [1] * 40)


def test_calibration_inner_splits_use_subset_indices_and_both_strata():
    x, y = sample()
    releases = pd.Series(["a", "b"] * 60)
    keep = np.arange(0, 120, 3)
    cv = ReleaseStratifiedCV(releases)
    covered = []
    for train, valid in cv.split(x.iloc[keep], y[keep]):
        assert set(train).isdisjoint(valid)
        assert set(x.iloc[keep].iloc[valid].index) <= set(keep)
        assert set(y[keep][train]) == {0, 1}
        covered.extend(valid)
    assert sorted(covered) == list(range(len(keep)))


def test_smote_respects_binary_sex_and_does_not_resample_predictions():
    x, y = sample()
    pipeline = smote_logistic().fit(x, y)
    assert pipeline.predict_proba(x.iloc[:7]).shape == (7, 2)
    scaled = pipeline.named_steps["scale"].transform(x)
    resampled, labels = pipeline.named_steps["smote"].fit_resample(scaled, y)
    assert set(resampled[:, 3]) == {1, 2}
    assert (labels == 0).sum() == (labels == 1).sum()


@pytest.mark.parametrize("name", ["random_forest", "lightgbm", "xgboost", "catboost"])
def test_all_requested_estimators_clone_and_produce_valid_probabilities(name):
    x, y = sample()
    estimator, grid = candidates()[name]
    estimator = clone(estimator)
    estimator.set_params(**({"iterations": 5} if name == "catboost" else {"n_estimators": 5}))
    estimator.fit(x, y)
    probabilities = estimator.predict_proba(x.iloc[:5])
    assert probabilities.shape == (5, 2)
    assert np.isfinite(probabilities).all()
    np.testing.assert_allclose(probabilities.sum(axis=1), 1)
    assert len(grid) == 3


def test_simplicity_rule_retains_logistic_if_within_margin():
    frame = pd.DataFrame({"model": ["logistic", "catboost", "random_forest"],
                          "average_precision": [.52, .529, .523]})
    assert rank_choice(frame) == "logistic"
    frame.loc[frame.model.eq("catboost"), "average_precision"] = .55
    assert rank_choice(frame) == "catboost"
