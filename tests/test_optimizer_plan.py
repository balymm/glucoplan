import pytest

from glucoplan.optimizer.plan import Recipe, Targets, build_plan


def recipe(rid, peak=None, kcal=500.0, cost=100.0, accepted=True, carbs=40.0):
    return Recipe(recipe_id=rid, name=rid, kcal=kcal, protein_g=20.0, fat_g=15.0,
                  carbs_g=carbs, cost_kzt=cost, accepted=accepted, glucose_peak=peak)


def test_plan_fills_every_slot_within_budget_and_calories():
    recipes = [recipe("A", peak=30, cost=1000), recipe("B", peak=50, cost=1200),
               recipe("C", peak=40, cost=800)]
    targets = Targets(days=2, budget_kzt=6000, kcal_per_day=1500, kcal_tolerance=0, max_uses=2)

    plan = build_plan(recipes, targets)

    assert plan.status == "Optimal"
    assert len(plan.days) == 2
    for day in plan.days:
        assert set(day) == {"breakfast", "lunch", "dinner"}
    assert plan.total_cost_kzt <= 6000


def test_objective_prefers_lower_glucose_peak():
    recipes = [recipe("A", peak=10), recipe("B", peak=20),
               recipe("C", peak=60), recipe("D", peak=70)]
    targets = Targets(days=1, budget_kzt=10_000, kcal_per_day=1500, kcal_tolerance=0, max_uses=1)

    plan = build_plan(recipes, targets)

    assert plan.status == "Optimal"
    assert set(plan.days[0].values()) == {"A", "B", "C"}
    assert plan.peak_score == pytest.approx(90)


def test_budget_too_small_is_reported_not_raised():
    recipes = [recipe("A", cost=100)]
    targets = Targets(days=1, budget_kzt=200, kcal_per_day=1500, kcal_tolerance=0, max_uses=3)

    plan = build_plan(recipes, targets)

    assert plan.status == "Infeasible"
    assert plan.days is None
    assert plan.total_cost_kzt is None


def test_unaccepted_recipes_are_never_planned():
    recipes = [recipe("A", peak=1, accepted=False), recipe("B", peak=50), recipe("C", peak=60)]
    targets = Targets(days=1, budget_kzt=10_000, kcal_per_day=1500, kcal_tolerance=0, max_uses=3)

    plan = build_plan(recipes, targets)

    assert plan.status == "Optimal"
    assert set(plan.days[0].values()) <= {"B", "C"}


def test_carbs_stand_in_for_glucose_peak_until_m3_exists():
    recipes = [recipe("LOWCARB", carbs=5), recipe("MID", carbs=40),
               recipe("HICARB", carbs=90), recipe("EXTRA", carbs=95)]
    targets = Targets(days=1, budget_kzt=10_000, kcal_per_day=1500, kcal_tolerance=0, max_uses=1)

    plan = build_plan(recipes, targets)

    assert plan.status == "Optimal"
    assert set(plan.days[0].values()) == {"LOWCARB", "MID", "HICARB"}


def test_unknown_macro_limit_is_rejected():
    with pytest.raises(ValueError):
        Targets(days=1, budget_kzt=100, kcal_per_day=1500, macro_limits={"sugar_g": (0, 50)})
