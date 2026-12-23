"""Tests for M3 glucose response ([W1-T5]). They use made-up data only."""
import numpy as np
import pandas as pd
import pytest

from glucoplan.body_response.data import clean_meal_type, load_cgmacros
from glucoplan.body_response.evaluate import compare_models, lopo_predict, make_xgb
from glucoplan.body_response.features import FEATURE_SETS, build_features, clean_meals
from glucoplan.body_response.model import predict_response, train_final
from glucoplan.body_response.synthetic import write_fake_cgmacros
from glucoplan.body_response.targets import compute_meal_responses


def _one_meal(curve_fn, step=15, sensor="libre"):
    ts = pd.date_range("2022-01-01 06:00", periods=8 * 60, freq="min")
    minute = np.arange(len(ts))
    t0 = 120  # meal at 08:00
    g = np.array([curve_fn(m - t0) for m in minute], dtype=float)
    g[minute % step != 0] = np.nan
    cgm = pd.DataFrame({"subject": 1, "timestamp": ts, "libre": g, "dexcom": np.nan,
                        "hr": 70.0, "mets": 1.2, "activity_kcal": 1.0})
    meals = pd.DataFrame({"subject": [1], "timestamp": [ts[t0]], "meal_type": ["lunch"], "kcal": [500.0],
                          "carbs": [60.0], "protein": [20.0], "fat": [15.0], "fiber": [5.0], "amount_consumed": [100.0]})
    return compute_meal_responses(cgm, meals, sensor=sensor)


def test_flat_curve_has_zero_response():
    r = _one_meal(lambda m: 100.0)
    assert len(r) == 1
    assert r.loc[0, "baseline"] == pytest.approx(100)
    assert r.loc[0, "rise"] == pytest.approx(0)
    assert r.loc[0, "iauc"] == pytest.approx(0)
    assert r.loc[0, "auc"] == pytest.approx(100 * 120)


def test_triangle_curve_iauc_and_peak():
    # rises linearly to +60 at minute 60, back to baseline at 120 -> iAUC = 0.5 * 120 * 60
    r = _one_meal(lambda m: 100 + (60 - abs(m - 60)) if 0 <= m <= 120 else 100)
    assert r.loc[0, "rise"] == pytest.approx(60)
    assert r.loc[0, "peak_time"] == 60
    assert r.loc[0, "iauc"] == pytest.approx(3600, rel=0.02)


def test_dip_below_baseline_is_clipped_in_iauc():
    r = _one_meal(lambda m: 100 - 20 if 0 < m <= 120 else 100, step=1)
    assert r.loc[0, "iauc"] == pytest.approx(0)
    assert r.loc[0, "rise"] == pytest.approx(0)


def test_meal_without_glucose_is_dropped():
    r = _one_meal(lambda m: np.nan if m >= -60 else 100)
    assert r.empty


def test_meal_type_cleaning():
    assert clean_meal_type("Breakfast") == "breakfast"
    assert clean_meal_type("snack 1") == "snack"
    assert clean_meal_type("Snacks") == "snack"
    assert np.isnan(clean_meal_type(np.nan))


@pytest.fixture(scope="module")
def fake_dataset(tmp_path_factory):
    root = write_fake_cgmacros(tmp_path_factory.mktemp("cgm") / "CGMacros", n_people=6, days=3, seed=1)
    cgm, meals, bio = load_cgmacros(root.parent)
    df = clean_meals(build_features(compute_meal_responses(cgm, meals), bio))
    return df


def test_loader_and_features(fake_dataset):
    df = fake_dataset
    assert df["subject"].nunique() == 6
    assert set(FEATURE_SETS["all"]) <= set(df.columns)
    assert df["meal_type"].isin(["breakfast", "lunch", "dinner", "snack"]).all()
    assert (df["iauc"] >= 0).all()


def test_lopo_predicts_every_meal(fake_dataset):
    pred = lopo_predict(make_xgb(n_estimators=20), fake_dataset, FEATURE_SETS["meal"], "iauc")
    assert not np.isnan(pred).any()


def test_compare_models_table(fake_dataset):
    table, preds = compare_models(fake_dataset)
    assert len(table) == 4
    assert preds.shape == (len(fake_dataset), 4)
    assert np.isnan(table.loc["Mean (always predict average)", "r"])


def test_predict_response_increases_with_carbs(fake_dataset):
    bundle = train_final(fake_dataset)
    profile = {"age": 50, "female": 1, "bmi": 30, "a1c": 6.5}
    low = predict_response(bundle, {"carbs": 15, "protein": 20, "fat": 10, "fiber": 3, "kcal": 230, "meal_type": "lunch"}, profile)
    high = predict_response(bundle, {"carbs": 100, "protein": 20, "fat": 10, "fiber": 3, "kcal": 570, "meal_type": "lunch"}, profile)
    assert high > low


def test_missing_column_error_lists_columns(tmp_path):
    folder = tmp_path / "CGMacros-001"
    folder.mkdir()
    pd.DataFrame({"Timestamp": ["2022-01-01 00:00"], "Libre GL": [100]}).to_csv(folder / "CGMacros-001.csv", index=False)
    pd.DataFrame({"subject": [1], "A1c PDL (Lab)": [5.5]}).to_csv(tmp_path / "bio.csv", index=False)
    with pytest.raises(KeyError, match="Columns in file"):
        load_cgmacros(tmp_path)


def test_big_ideas_loader(tmp_path):
    from glucoplan.body_response.big_ideas import load_big_ideas

    (tmp_path / "001").mkdir()
    (tmp_path / "Demographics.csv").write_text("ID,Gender,HbA1c\n1,FEMALE,5.9\n")
    rows = ["Index,Timestamp (YYYY-MM-DDThh:mm:ss),Event Type,Event Subtype,Glucose Value (mg/dL)",
            "1,,FirstName,,"]
    ts = pd.date_range("2020-02-14 06:00", periods=60, freq="5min")
    for i, t in enumerate(ts):
        g = 100 + (40 if 8 <= i <= 30 else 0)
        rows.append(f"{i + 2},{t:%Y-%m-%d %H:%M:%S},EGV,,{g}")
    (tmp_path / "001" / "Dexcom_001.csv").write_text("\n".join(rows) + "\n")
    (tmp_path / "001" / "Food_Log_001.csv").write_text(
        "date,time,time_begin,time_end,logged_food,amount,unit,searched_food,calorie,total_carb,dietary_fiber,sugar,protein,total_fat\n"
        "2020-02-14,06:30:00,2020-02-14 06:30:00,,Oats,1,cup,Oats,300,50,5,10,10,5\n"
        "2020-02-14,06:30:00,2020-02-14 06:30:00,,Milk,1,cup,Milk,120,12,,12,8,5\n")
    cgm, meals, bio = load_big_ideas(tmp_path)
    assert len(meals) == 1 and meals.loc[0, "carbs"] == 62 and meals.loc[0, "meal_type"] == "breakfast"
    assert bio.loc[0, "subject"] == 1001 and bio.loc[0, "female"] == 1.0
    r = compute_meal_responses(cgm, meals, sensor="dexcom")
    assert len(r) == 1 and r.loc[0, "rise"] == pytest.approx(40)
