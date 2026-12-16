from dataclasses import replace

import pytest

from glucoplan.optimizer import Plan, Recipe, Targets, build_plan
from glucoplan.weight_forecast import feedback
from glucoplan.weight_forecast import WeightProfile
from glucoplan.weight_forecast.feedback import daily_menu_calories, plan_with_feedback


PROFILE = WeightProfile(80, 1800, 35, False, False)
TARGETS = Targets(days=1, budget_kzt=300, kcal_per_day=1800, kcal_tolerance=0,
                  macro_limits={"protein_g": (60, 60)}, max_uses=3)


def recipe(kcal):
    return Recipe(str(kcal), str(kcal), kcal, 20, 15, 40, 100)


RECIPES = [recipe(kcal) for kcal in (400, 500, 600, 700, 800)]


def run(recipes=RECIPES, targets=TARGETS, **options):
    defaults = dict(min_target_kcal_day=1200, max_target_kcal_day=2400,
                    repeat_pattern=True, goal_tolerance_kg=0.05)
    return plan_with_feedback(PROFILE, recipes, targets, **(defaults | options))


def test_daily_totals_follow_portions_and_order():
    days = [{"breakfast": "400", "lunch": "600", "dinner": "700"},
            {"breakfast": "500", "lunch": "700", "dinner": "700"}]
    assert daily_menu_calories(Plan("Optimal", days, 600, 0), RECIPES) == (1700, 1900)


def test_repeated_week_uses_achieved_calories_and_original_budget():
    targets = replace(TARGETS, days=7, budget_kzt=2100, max_uses=7, kcal_tolerance=25)
    recipes = [recipe(450), recipe(650), recipe(680)]
    result = run(recipes, targets)
    assert result.stop_reason == "not_requested"
    assert len(result.attempts) == 1
    assert result.plan.total_cost_kzt == 2100
    assert result.forecast.input_pattern_days == 7
    assert [d.intake_kcal for d in result.forecast.daily] == [1780] * 56


@pytest.mark.parametrize("change", ["duplicate", "missing", "unknown", "unaccepted"])
def test_invalid_recipe_mapping_is_never_silently_filled(change):
    meals = {"breakfast": "400", "lunch": "500", "dinner": "600"}
    recipes = RECIPES.copy()
    if change == "duplicate":
        recipes.append(recipe(400))
    elif change == "missing":
        del meals["lunch"]
    elif change == "unknown":
        meals["lunch"] = "unknown"
    else:
        recipes[0] = replace(recipes[0], accepted=False)
    with pytest.raises(ValueError):
        daily_menu_calories(Plan("Optimal", [meals], 300, 0), recipes)


@pytest.mark.parametrize("goal,expected", [(79.3, 1700), (80.7, 1900)])
def test_retry_reoptimizes_from_original_profile(goal, expected):
    result = run(goal_weight_kg=goal)
    assert result.stop_reason == "within_tolerance"
    assert [a.target_kcal_day for a in result.attempts] == [1800, expected]
    assert result.selected_attempt == 2
    assert result.forecast.initial_weight_kg == 80
    assert abs(result.forecast.final_weight_kg - goal) <= 0.05
    assert daily_menu_calories(result.plan, RECIPES) == (expected,)
    assert result.forecast.daily[0].intake_kcal == expected
    assert TARGETS.kcal_per_day == 1800


def test_infeasible_budget_has_no_projection():
    result = run(targets=replace(TARGETS, budget_kzt=299), goal_weight_kg=79)
    assert result.stop_reason == "infeasible"
    assert result.plan is result.forecast is result.selected_attempt is None
    assert len(result.attempts) == 1
    assert result.attempts[0].optimizer_status == "Infeasible"
    assert result.attempts[0].goal_gap_kg is None


def test_failed_retry_keeps_matching_feasible_menu_and_forecast():
    result = run([recipe(600)], goal_weight_kg=79)
    assert result.stop_reason == "infeasible"
    assert [a.optimizer_status for a in result.attempts] == ["Optimal", "Infeasible"]
    assert result.attempts[-1].goal_gap_kg is None
    assert result.selected_attempt == 1
    assert result.forecast.goal_gap_kg == 1
    assert daily_menu_calories(result.plan, RECIPES) == (1800,)


def test_overshoot_keeps_closest_pair_without_repeating_target():
    result = run(goal_weight_kg=79.8)
    assert result.stop_reason == "oscillation"
    assert [a.target_kcal_day for a in result.attempts] == [1800, 1700]
    assert result.selected_attempt == 1
    assert result.forecast.final_weight_kg == 80
    assert daily_menu_calories(result.plan, RECIPES) == (1800,)


def test_bound_allows_shorter_step_of_at_least_100():
    result = run(goal_weight_kg=75, min_target_kcal_day=1650, step_kcal_day=200,
                 targets=replace(TARGETS, kcal_tolerance=50))
    assert [a.target_kcal_day for a in result.attempts] == [1800, 1650]
    assert result.stop_reason == "target_bound"


def test_five_retries_leave_unmet_goal_visible():
    result = run(goal_weight_kg=70)
    assert result.stop_reason == "retry_limit"
    assert [a.target_kcal_day for a in result.attempts] == [1800, 1700, 1600, 1500, 1400, 1300]
    assert result.forecast.goal_status == "above_goal"
    assert result.selected_attempt == 6


@pytest.mark.parametrize("options", [
    {"repeat_pattern": False}, {"step_kcal_day": 99}, {"step_kcal_day": 201},
    {"min_target_kcal_day": 1801}, {"max_target_kcal_day": 1799},
])
def test_reject_invalid_request_even_when_menu_is_infeasible(options):
    with pytest.raises(ValueError):
        run(targets=replace(TARGETS, budget_kzt=0), **options)


@pytest.mark.parametrize("goal", [79.5, 80.5])
def test_exact_tolerance_stops_after_one_call(goal):
    result = run(goal_weight_kg=goal, goal_tolerance_kg=0.5)
    assert result.stop_reason == "within_tolerance"
    assert len(result.attempts) == 1
    assert abs(result.forecast.goal_gap_kg) == 0.5


def test_week_preserves_varying_meals_across_eight_weeks(monkeypatch):
    days = [dict(breakfast="500", lunch="600", dinner=str(k))
            for k in (600, 700, 500, 400, 800, 600, 500)]
    menu = Plan("Optimal", days, 2100, 840)
    monkeypatch.setattr(feedback, "build_plan", lambda recipes, targets: menu)
    targets = replace(TARGETS, days=7, budget_kzt=2100, max_uses=10,
                      kcal_per_day=1700, kcal_tolerance=200)
    result = run(targets=targets)
    expected = [1700, 1800, 1600, 1500, 1900, 1700, 1600]
    assert [d.intake_kcal for d in result.forecast.daily] == expected * 8
    assert len(result.plan.days) == 7
    assert result.plan.total_cost_kzt == 2100


def test_every_solve_preserves_menu_constraints(monkeypatch):
    # Give the solver attractive alternatives that violate individual constraints.
    recipes = RECIPES + [
        replace(recipe(600), recipe_id="excluded", accepted=False, glucose_peak=0),
        replace(recipe(600), recipe_id="expensive", cost_kzt=101, glucose_peak=0),
        replace(recipe(600), recipe_id="low-protein", protein_g=1, glucose_peak=0),
    ]
    targets = replace(TARGETS, max_uses=1)
    calls = []

    def audited_solve(catalog, request):
        assert request == replace(targets, kcal_per_day=request.kcal_per_day)
        assert catalog == recipes
        plan = build_plan(catalog, request)
        assert plan.status == "Optimal"
        selected = [next(r for r in catalog if r.recipe_id == rid)
                    for rid in plan.days[0].values()]
        assert len({r.recipe_id for r in selected}) == 3
        assert all(r.accepted for r in selected)
        assert sum(r.cost_kzt for r in selected) <= targets.budget_kzt
        assert sum(r.protein_g for r in selected) == 60
        assert sum(r.kcal for r in selected) == request.kcal_per_day
        calls.append(request.kcal_per_day)
        return plan

    monkeypatch.setattr(feedback, "build_plan", audited_solve)
    result = run(recipes, targets, goal_weight_kg=78.65)
    assert result.stop_reason == "within_tolerance"
    assert calls == [1800, 1700, 1600]
    assert result.selected_attempt == 3


def test_nonoptimal_solver_status_does_not_create_a_forecast(monkeypatch):
    monkeypatch.setattr(feedback, "build_plan", lambda *_: Plan("Not Solved", None, None, None))
    result = run()
    assert result.stop_reason == "optimizer_failed"
    assert result.attempts[0].optimizer_status == "Not Solved"
    assert result.forecast is result.plan is None


def test_no_accepted_recipes_requires_no_solve():
    result = run([replace(recipe(600), accepted=False)])
    assert result.stop_reason == "no_accepted_recipes"
    assert not result.attempts
    assert result.forecast is result.plan is None
