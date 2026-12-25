import numpy as np
import pandas as pd
import pytest
pytest.importorskip("catboost")
pytest.importorskip("lightgbm")
from src.glucoplan.screening.extended_features import (
    DIET, FEATURE_SETS, normalize_features, preprocessing,
)


def raw(**changes):
    return {"BPQ020": 2, "SMQ020": 2, "SMQ040": np.nan, "PAD680": 300,
            "DR1DRSTZ": 1, **{field: 0. for field in DIET.values()}, **changes}


def test_unknown_codes_are_not_negative_answers_or_real_measurements():
    frame = pd.DataFrame([raw(BPQ020=9, SMQ020=7, PAD680=9999), raw()])
    result = normalize_features(frame)
    assert result.loc[0, ["hypertension_history", "cigarette_status", "sitting_minutes_day"]].isna().all()
    assert result.loc[1, "hypertension_history"] == 0
    assert result.loc[1, "cigarette_status"] == 0


def test_reliable_zero_intake_is_preserved_and_unreliable_recall_is_missing():
    frame = pd.DataFrame([raw(), raw(DR1DRSTZ=2), raw(DR1TKCAL=-1, DR1TCARB=np.inf)])
    result = normalize_features(frame)
    assert result.loc[0, list(DIET)].eq(0).all()
    assert result.loc[1, list(DIET)].isna().all()
    assert result.loc[2, ["daily_kcal", "daily_carbs_g"]].isna().all()


@pytest.mark.parametrize("answer,expected", [(1, 2), (2, 2), (3, 1), (9, None)])
def test_smoking_followup_and_structural_skips(answer, expected):
    result = normalize_features(pd.DataFrame([raw(SMQ020=1, SMQ040=answer)]))
    if expected is None:
        assert pd.isna(result.loc[0, "cigarette_status"])
    else:
        assert result.loc[0, "cigarette_status"] == expected


@pytest.mark.parametrize("name", ["logistic", "random_forest", "lightgbm", "xgboost", "catboost"])
def test_imputation_is_training_only_and_categories_supported(name):
    fields = FEATURE_SETS["extended"]
    frame = pd.DataFrame([{**dict.fromkeys(fields, 20.), "sex_nhanes": 1,
                           "hypertension_history": np.nan, "cigarette_status": 0},
                          {**dict.fromkeys(fields, 40.), "sex_nhanes": 2,
                           "hypertension_history": 1., "cigarette_status": 2}])
    frame.loc[0, "daily_kcal"] = np.nan
    transform = preprocessing(fields, name)
    transform.fit(frame)
    numeric = transform.named_transformers_["numeric"].named_steps["impute"]
    index = numeric.feature_names_in_.tolist().index("daily_kcal")
    assert numeric.statistics_[index] == 40
    validation = frame.iloc[:1].copy()
    validation["daily_kcal"] = 1000000
    result = transform.transform(validation)
    assert len(result) == 1
    assert numeric.statistics_[index] == 40
    if name == "catboost":
        assert result.sex_nhanes.iloc[0] == "1"
        assert result.hypertension_history.iloc[0] == "-1"
    else:
        assert np.isfinite(result.to_numpy()).all()


def test_raw_feature_count_and_leakage_allowlist():
    assert [len(v) for v in FEATURE_SETS.values()] == [4, 7, 13]
    assert set(FEATURE_SETS["extended"]).isdisjoint({"LBXGH", "DIQ010", "DIQ070", "DRQSDT7", "release", "SEQN"})


def test_fast_bootstrap_ap_matches_sklearn_with_ties_and_zero_counts():
    from sklearn.metrics import average_precision_score
    from src.glucoplan.screening.bootstrap_ap import prepare_ap, bootstrap_ap
    rng = np.random.default_rng(42)
    labels = np.array([0, 1] * 50)
    scores = rng.integers(0, 8, len(labels)) / 8
    prepared = prepare_ap(labels, scores)
    for _ in range(30):
        counts = np.bincount(rng.choice(len(labels), len(labels), replace=True), minlength=len(labels))
        assert bootstrap_ap(prepared, counts) == pytest.approx(
            average_precision_score(labels, scores, sample_weight=counts), abs=1e-12)
