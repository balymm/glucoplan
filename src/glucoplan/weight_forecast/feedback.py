"""Project optimizer menus and retry with bounded calorie targets."""

from dataclasses import dataclass, replace
from math import fsum, isclose

from ..optimizer.plan import MEALS, Plan, Recipe, Targets, build_plan

from .model import EnergyParameters, WeightForecast, WeightProfile, _number, _validate_request, forecast_weight

MAX_RETRIES = 5


@dataclass(frozen=True)
class Attempt:
    target_kcal_day: float
    optimizer_status: str
    goal_gap_kg: float | None


@dataclass(frozen=True)
class FeedbackResult:
    plan: Plan | None
    forecast: WeightForecast | None
    selected_attempt: int | None  # One-based index in attempts.
    attempts: tuple[Attempt, ...]
    stop_reason: str


def daily_menu_calories(plan: Plan, recipes: list[Recipe]) -> tuple[float, ...] | None:
    """Sum one portion per meal, in menu order, for an optimal plan."""
    if plan.status != "Optimal":
        return None
    if not plan.days:
        raise ValueError("Optimal plan has no days")
    by_id = {recipe.recipe_id: recipe for recipe in recipes}
    if len(by_id) != len(recipes):
        raise ValueError("Duplicate recipe IDs make the menu ambiguous")

    totals = []
    for day, meals in enumerate(plan.days, 1):
        if not isinstance(meals, dict) or meals.keys() != set(MEALS):
            raise ValueError(f"Missing or extra meal on day {day}")
        portions = []
        for meal in MEALS:
            recipe = by_id.get(meals[meal])
            if recipe is None or not recipe.accepted:
                raise ValueError(f"Unknown or unaccepted recipe on day {day} at {meal}")
            portions.append(_number("Recipe.kcal", recipe.kcal, allow_zero=True))
        totals.append(fsum(portions))
    return tuple(totals)


def plan_with_feedback(
    profile: WeightProfile,
    recipes: list[Recipe],
    targets: Targets,
    *,
    min_target_kcal_day: float,
    max_target_kcal_day: float,
    step_kcal_day: float = 100,
    horizon_days: int = 56,
    repeat_pattern: bool = False,
    goal_weight_kg: float | None = None,
    goal_tolerance_kg: float = 0.5,
    parameters: EnergyParameters = EnergyParameters(),
) -> FeedbackResult:
    """Keep the feasible menu closest to the goal, breaking ties by earliest attempt."""
    options = dict(horizon_days=horizon_days, repeat_pattern=repeat_pattern,
                   goal_weight_kg=goal_weight_kg, goal_tolerance_kg=goal_tolerance_kg,
                   parameters=parameters)
    _validate_request(profile, targets.days, **options)
    low = _number("min_target_kcal_day", min_target_kcal_day)
    high = _number("max_target_kcal_day", max_target_kcal_day)
    target = _number("kcal_per_day", targets.kcal_per_day)
    step = _number("step_kcal_day", step_kcal_day)
    if not low <= target <= high:
        raise ValueError("Initial calorie target must be within the supplied bounds")
    if not 100 <= step <= 200:
        raise ValueError("step_kcal_day must be between 100 and 200")
    if len({r.recipe_id for r in recipes}) != len(recipes):
        raise ValueError("Duplicate recipe IDs make the menu ambiguous")
    if not any(recipe.accepted for recipe in recipes):
        return FeedbackResult(None, None, None, (), "no_accepted_recipes")

    attempts = []
    best_plan = best_forecast = selected = None
    best_distance = float("inf")
    for retry in range(MAX_RETRIES + 1):
        plan = build_plan(recipes, replace(targets, kcal_per_day=target))
        calories = daily_menu_calories(plan, recipes)
        if calories is None:
            attempts.append(Attempt(target, plan.status, None))
            reason = "infeasible" if plan.status == "Infeasible" else "optimizer_failed"
            break
        if len(calories) != targets.days:
            raise ValueError("Optimizer returned an unexpected number of days")

        forecast = forecast_weight(profile, calories, **options)
        gap = forecast.goal_gap_kg
        attempts.append(Attempt(target, plan.status, gap))
        distance = abs(gap) if gap is not None else 0.0
        if distance < best_distance:
            best_plan, best_forecast, selected = plan, forecast, len(attempts)
            best_distance = distance
        if gap is None or forecast.goal_status == "within_tolerance":
            reason = forecast.goal_status
            break
        if retry == MAX_RETRIES:
            reason = "retry_limit"
            break

        candidate = max(low, target - step) if gap > 0 else min(high, target + step)
        if abs(candidate - target) < 100:
            reason = "target_bound"
            break
        if any(isclose(candidate, a.target_kcal_day, abs_tol=1e-8) for a in attempts):
            reason = "oscillation"
            break
        target = candidate

    return FeedbackResult(best_plan, best_forecast, selected, tuple(attempts), reason)
