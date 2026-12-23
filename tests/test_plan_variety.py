import pulp

from glucoplan.optimizer.plan import Recipe, Targets, build_plan


def dish(rid, kcal=600.0):
    return Recipe(recipe_id=rid, name=rid, kcal=kcal, protein_g=20.0, fat_g=10.0,
                  carbs_g=50.0, cost_kzt=100.0)


def test_default_one_per_day_gives_three_different_dishes_in_a_day():
    recipes = [dish(f"r{i}") for i in range(4)]
    plan = build_plan(recipes, Targets(days=1, budget_kzt=100_000, kcal_per_day=1800,
                                       kcal_tolerance=100, max_uses=5, max_per_day=1))

    assert plan.status in ("Optimal", "Feasible")
    assert len(set(plan.days[0].values())) == 3


def test_max_per_day_three_allows_the_same_dish_three_times():
    plan = build_plan([dish("A")], Targets(days=1, budget_kzt=100_000, kcal_per_day=1800,
                                           kcal_tolerance=100, max_uses=3, max_per_day=3))

    assert plan.status in ("Optimal", "Feasible")
    assert set(plan.days[0].values()) == {"A"}


def test_one_dish_with_max_per_day_one_is_infeasible_for_three_meals():
    plan = build_plan([dish("A")], Targets(days=1, budget_kzt=100_000, kcal_per_day=1800,
                                           kcal_tolerance=100, max_uses=3, max_per_day=1))

    assert plan.status == "Infeasible"
    assert plan.days is None


def test_max_per_day_must_be_positive():
    try:
        Targets(days=1, budget_kzt=1, kcal_per_day=1, max_per_day=0)
    except ValueError as err:
        assert "max_per_day" in str(err)
    else:
        raise AssertionError("expected ValueError")
