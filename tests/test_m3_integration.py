"""M3 hand-off to the optimizer and the /glucose-response route. Made-up data only."""
import pytest
from fastapi.testclient import TestClient

from glucoplan.api import glucose
from glucoplan.api.main import create_app
from glucoplan.body_response.data import load_cgmacros
from glucoplan.body_response.features import build_features, clean_meals
from glucoplan.body_response.model import save_model, train_final
from glucoplan.body_response.recipes import fill_glucose_peaks
from glucoplan.body_response.synthetic import write_fake_cgmacros
from glucoplan.body_response.targets import compute_meal_responses
from glucoplan.optimizer import Recipe, Targets, build_plan

PROFILE = {"age": 55, "female": 1, "bmi": 31, "a1c": 6.8}


@pytest.fixture(scope="module")
def bundle(tmp_path_factory):
    root = write_fake_cgmacros(tmp_path_factory.mktemp("cgm") / "CGMacros", n_people=6, days=3, seed=2)
    cgm, meals, bio = load_cgmacros(root.parent)
    return train_final(clean_meals(build_features(compute_meal_responses(cgm, meals), bio)))


@pytest.fixture(scope="module")
def model_path(bundle, tmp_path_factory):
    path = tmp_path_factory.mktemp("models") / "m3.joblib"
    save_model(bundle, path)
    return path


def _recipe(rid, carbs, cost=500):
    return Recipe(recipe_id=rid, name=rid, kcal=4 * carbs + 4 * 25 + 9 * 15, protein_g=25, fat_g=15,
                  carbs_g=carbs, cost_kzt=cost)


def test_fill_sets_every_peak_and_keeps_other_fields(bundle):
    recipes = [_recipe("low", 15), _recipe("high", 110)]
    filled = fill_glucose_peaks(bundle, recipes, PROFILE)
    assert all(r.glucose_peak is not None and r.glucose_peak >= 0 for r in filled)
    assert filled[1].glucose_peak > filled[0].glucose_peak
    assert [r.cost_kzt for r in filled] == [500, 500]
    assert recipes[0].glucose_peak is None  # originals untouched


def test_unknown_profile_field_is_rejected(bundle):
    with pytest.raises(ValueError, match="unknown profile fields"):
        fill_glucose_peaks(bundle, [_recipe("a", 30)], {"weight": 80})


def test_optimizer_prefers_lower_m3_response(bundle):
    recipes = fill_glucose_peaks(bundle, [_recipe(f"r{c}", c) for c in (20, 40, 60, 80, 100, 120)], PROFILE)
    kcal = sorted(r.kcal for r in recipes)
    targets = Targets(days=1, budget_kzt=10_000, kcal_per_day=sum(kcal[:3]), kcal_tolerance=2000, max_uses=1)
    plan = build_plan(recipes, targets)
    assert plan.status == "Optimal"
    chosen = set(plan.days[0].values())
    assert chosen == {"r20", "r40", "r60"}


@pytest.fixture
def client(model_path, monkeypatch):
    monkeypatch.setenv("GLUCOPLAN_M3_MODEL", str(model_path))
    glucose._load.cache_clear()
    with TestClient(create_app()) as c:
        yield c
    glucose._load.cache_clear()


def test_route_returns_one_prediction_per_meal(client):
    body = {"profile": {"age": 55, "female": True, "bmi": 31, "a1c": 6.8},
            "meals": [{"carbs_g": 20, "protein_g": 25, "fat_g": 15},
                      {"carbs_g": 100, "protein_g": 25, "fat_g": 15, "fiber_g": 4, "meal_type": "dinner", "hour": 19}]}
    r = client.post("/glucose-response", json=body)
    assert r.status_code == 200
    data = r.json()
    assert data["target"] == "iauc" and data["unit"] == "mg/dL*min"
    assert len(data["predictions"]) == 2
    assert data["predictions"][1] > data["predictions"][0]


def test_route_rejects_bad_input(client):
    r = client.post("/glucose-response", json={"profile": {"age": 10, "female": True, "bmi": 31, "a1c": 6.8},
                                               "meals": [{"carbs_g": 20, "protein_g": 5, "fat_g": 1}]})
    assert r.status_code == 422


def test_route_503_without_model(monkeypatch, tmp_path):
    monkeypatch.setenv("GLUCOPLAN_M3_MODEL", str(tmp_path / "missing.joblib"))
    glucose._load.cache_clear()
    with TestClient(create_app()) as c:
        r = c.post("/glucose-response", json={"profile": {"age": 40, "female": False, "bmi": 25, "a1c": 5.4},
                                              "meals": [{"carbs_g": 20, "protein_g": 5, "fat_g": 1}]})
    assert r.status_code == 503
    assert c.get("/health").status_code == 200
