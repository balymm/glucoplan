from dataclasses import asdict, replace
import json
from math import exp

import pytest
from glucoplan.weight_forecast import EnergyParameters, WeightProfile, forecast_weight


def profile(**changes):
    return replace(WeightProfile(80., 2300., 35, False, False), **changes)


def test_maintenance_and_eight_week_checkpoints():
    result = forecast_weight(profile(), [2300.] * 7, repeat_pattern=True)
    assert result.final_weight_kg == 80
    assert result.change_kg == 0
    assert len(result.daily) == 56
    assert [point.day for point in result.checkpoints] == list(range(0, 57, 7))
    assert result.goal_status == "not_requested"
    assert result.pattern_repeated


def test_constant_tdee_reference_has_exact_energy_accounting():
    result = forecast_weight(profile(), [1800.] * 56, parameters=EnergyParameters(7700, 0))
    assert result.model_version == "constant_tdee_reference_v1"
    assert result.final_weight_kg == pytest.approx(80 - 500 * 56 / 7700, abs=1e-10)
    assert sum(day.energy_balance_kcal for day in result.daily) == pytest.approx(7700 * result.change_kg)
    assert all(day.mean_expenditure_kcal == 2300 for day in result.daily)


def test_linearized_solution_matches_independent_closed_form():
    result = forecast_weight(profile(), [1800.] * 56)
    expected = 80 - 500 / 22 * (1 - exp(-22 * 56 / 7700))
    assert result.final_weight_kg == pytest.approx(expected, abs=1e-10)
    reference = forecast_weight(profile(), [1800.] * 56, parameters=EnergyParameters(7700, 0))
    assert reference.final_weight_kg < result.final_weight_kg < 80
    assert sum(day.intake_kcal - day.mean_expenditure_kcal for day in result.daily) == pytest.approx(7700 * result.change_kg)


@pytest.mark.parametrize("calories,direction", [(1800, -1), (2800, 1)])
def test_deficit_and_surplus_are_monotonic(calories, direction):
    result = forecast_weight(profile(), [calories] * 56)
    weights = [80] + [day.weight_kg for day in result.daily]
    assert all((b - a) * direction > 0 for a, b in zip(weights, weights[1:]))


def test_menu_repetition_is_explicit_and_preserves_order():
    pattern = [1800, 2300, 2800]
    with pytest.raises(ValueError, match="explicit"):
        forecast_weight(profile(), pattern)
    result = forecast_weight(profile(), pattern, horizon_days=8, repeat_pattern=True)
    assert [day.intake_kcal for day in result.daily] == (pattern * 3)[:8]
    assert [point.day for point in result.checkpoints] == [0, 7, 8]
    assert pattern == [1800, 2300, 2800]


def test_goal_does_not_change_the_physical_projection():
    plain = forecast_weight(profile(), [1800.] * 56)
    for goal, status in [(plain.final_weight_kg, "within_tolerance"), (70, "above_goal"), (90, "below_goal")]:
        result = forecast_weight(profile(), [1800.] * 56, goal_weight_kg=goal)
        assert result.daily == plain.daily
        assert result.goal_status == status
        assert result.goal_gap_kg == pytest.approx(result.final_weight_kg - goal)


def test_json_serialization_and_near_zero_response():
    result = forecast_weight(profile(), [1800.] * 56, parameters=EnergyParameters(7700, 1e-12))
    assert result.final_weight_kg == pytest.approx(80 - 500 * 56 / 7700, abs=1e-9)
    assert json.loads(json.dumps(asdict(result), allow_nan=False))["horizon_days"] == 56


@pytest.mark.parametrize("changes", [
    {"initial_weight_kg": 0}, {"initial_weight_kg": True}, {"initial_weight_kg": float("nan")},
    {"baseline_tdee_kcal_day": -1}, {"baseline_tdee_kcal_day": float("inf")},
    {"age_years": 17}, {"age_years": True}, {"age_years": 35.5},
    {"pregnant": True}, {"pregnant": None}, {"breastfeeding": True},
])
def test_invalid_or_out_of_scope_profiles_are_rejected(changes):
    with pytest.raises(ValueError):
        forecast_weight(profile(**changes), [2300.] * 56)


@pytest.mark.parametrize("values", [[], [1800] * 57, [float("nan")], [float("inf")], [-1], [True], ["1800"], "1800", {1800}, 1800])
def test_bad_calorie_series_is_rejected(values):
    with pytest.raises(ValueError):
        forecast_weight(profile(), values, repeat_pattern=True)


@pytest.mark.parametrize("settings", [{"horizon_days": 57}, {"horizon_days": 0}, {"horizon_days": True},
                                        {"repeat_pattern": 1}, {"goal_weight_kg": -1}, {"goal_tolerance_kg": -1}])
def test_invalid_settings_are_rejected(settings):
    with pytest.raises(ValueError):
        forecast_weight(profile(), [2300.] * 56, **settings)


@pytest.mark.parametrize("parameters", [EnergyParameters(0, 22), EnergyParameters(7700, -1),
                                         EnergyParameters(7700, float("nan")), EnergyParameters(True, 0)])
def test_invalid_parameters_are_rejected(parameters):
    with pytest.raises(ValueError):
        forecast_weight(profile(), [2300.] * 56, parameters=parameters)


def test_zero_intake_is_a_scenario_not_a_recommendation():
    result = forecast_weight(profile(), [0.], horizon_days=1)
    assert result.daily[0].intake_kcal == 0
    assert result.final_weight_kg < 80


def test_nonphysical_state_raises_instead_of_silently_clamping():
    with pytest.raises(ValueError, match="Nonphysical"):
        forecast_weight(profile(initial_weight_kg=1, baseline_tdee_kcal_day=100000), [0.], horizon_days=1,
                        parameters=EnergyParameters(7700, 0))
