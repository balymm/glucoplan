"""Run in-process by default, or against the local image with GLUCOPLAN_TEST_DOCKER=1."""
import json
import os
from dataclasses import asdict
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from glucoplan.api.main import create_app
from glucoplan.optimizer import Recipe, Targets
from glucoplan.weight_forecast import WeightProfile, forecast_weight
from glucoplan.weight_forecast.feedback import plan_with_feedback


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


@pytest.fixture(scope="module")
def client():
    if os.getenv("GLUCOPLAN_TEST_DOCKER") == "1":
        with httpx.Client(base_url="http://127.0.0.1:18000", trust_env=False, timeout=15) as live:
            yield live
    else:
        with TestClient(create_app()) as local:
            yield local


@pytest.fixture
def plan():
    return json.loads((EXAMPLES / "plan_request.json").read_text())


def test_forecast_matches_direct_calculation(client):
    data = json.loads((EXAMPLES / "weight_forecast_request.json").read_text())
    response = client.post("/weight-forecast", json=data)
    assert response.status_code == 200
    data["profile"] = WeightProfile(**data["profile"])
    expected = forecast_weight(**data)
    body = response.json()
    assert body["validation_status"] == expected.validation_status
    assert body["goal_status"] == expected.goal_status
    assert body["final_weight_kg"] == pytest.approx(expected.final_weight_kg, abs=1e-10)
    assert [d["intake_kcal"] for d in body["daily"]] == data["daily_calories_kcal"] * 8
    assert [d["weight_kg"] for d in body["daily"]] == pytest.approx(
        [d.weight_kg for d in expected.daily], abs=1e-10)
    assert [d["day"] for d in body["checkpoints"]] == list(range(0, 57, 7))


def test_plan_matches_direct_optimization(client, plan):
    response = client.post("/plan", json=plan)
    assert response.status_code == 200
    body = response.json()
    plan["profile"] = WeightProfile(**plan["profile"])
    plan["recipes"] = [Recipe(**r) for r in plan["recipes"]]
    plan["targets"] = Targets(**plan["targets"])
    expected = plan_with_feedback(**plan)
    assert body["stop_reason"] == expected.stop_reason == "within_tolerance"
    assert body["selected_attempt"] == expected.selected_attempt == 2
    # Equivalent menus may have different meal order on different CBC builds.
    assert sorted(body["plan"]["days"][0].values()) == sorted(expected.plan.days[0].values())
    assert body["plan"]["total_cost_kzt"] == expected.plan.total_cost_kzt
    for actual, attempt in zip(body["attempts"], expected.attempts, strict=True):
        assert actual == pytest.approx(asdict(attempt), abs=1e-10)
    assert body["forecast"]["final_weight_kg"] == pytest.approx(expected.forecast.final_weight_kg)
    assert body["forecast"]["validation_status"] == expected.forecast.validation_status


def test_infeasible_is_distinct_from_unmet_goal(client, plan):
    plan["min_target_kcal_day"] = 1800
    unmet = client.post("/plan", json=plan)
    assert unmet.status_code == 200
    assert unmet.json()["stop_reason"] == "target_bound"
    assert unmet.json()["plan"]["status"] == "Optimal"
    assert unmet.json()["forecast"]["goal_status"] == "above_goal"
    plan["targets"]["budget_kzt"] = 299
    infeasible = client.post("/plan", json=plan)
    assert infeasible.status_code == 200
    body = infeasible.json()
    assert body["stop_reason"] == "infeasible"
    assert body["selected_attempt"] is body["plan"] is body["forecast"] is None


@pytest.mark.parametrize("field,value", [
    ("repeat_pattern", False), ("step_kcal_day", 201), ("goal_weight_kg", "79.3"),
    ("min_target_kcal_day", 1900), ("unknown", True),
])
def test_invalid_options_are_rejected(client, plan, field, value):
    response = client.post("/plan", json={**plan, field: value})
    assert response.status_code == 422
    assert "forecast" not in response.json()


def test_invalid_recipes_and_macro_limits(client, plan):
    plan["recipes"][0]["recipe_id"] = "B"
    assert client.post("/plan", json=plan).status_code == 422
    plan["recipes"][0]["recipe_id"] = "A"
    plan["targets"]["macro_limits"] = {"fat_g": [80, 40]}
    assert client.post("/plan", json=plan).status_code == 422


@pytest.mark.parametrize("change", [{"age_years": 17}, {"pregnant": True}, {"initial_weight_kg": True}])
def test_invalid_profile_has_no_trajectory(client, plan, change):
    request = {"profile": plan["profile"] | change, "daily_calories_kcal": [1800], "horizon_days": 1}
    response = client.post("/weight-forecast", json=request)
    assert response.status_code == 422
    assert "daily" not in response.json()
    assert "baseline_tdee_kcal_day" not in response.text
