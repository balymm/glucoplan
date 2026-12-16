"""Deterministic, unvalidated energy-balance scenarios for up to eight weeks."""
from collections.abc import Sequence
from dataclasses import dataclass
from math import expm1, isfinite
from numbers import Real


@dataclass(frozen=True)
class WeightProfile:
    initial_weight_kg: float
    baseline_tdee_kcal_day: float
    age_years: int
    pregnant: bool
    breastfeeding: bool


@dataclass(frozen=True)
class EnergyParameters:
    # Research assumptions, not individualized or clinically fitted constants.
    energy_density_kcal_kg: float = 7700.0
    expenditure_sensitivity_kcal_day_kg: float = 22.0


@dataclass(frozen=True)
class DailyProjection:
    day: int
    intake_kcal: float
    mean_expenditure_kcal: float
    energy_balance_kcal: float
    weight_kg: float  # End of this modeled day.


@dataclass(frozen=True)
class WeightCheckpoint:
    day: int  # Includes day 0, every seventh day, and a partial final week.
    weight_kg: float


@dataclass(frozen=True)
class WeightForecast:
    model_version: str
    parameters: EnergyParameters
    initial_weight_kg: float
    baseline_tdee_kcal_day: float
    horizon_days: int
    input_pattern_days: int
    pattern_repeated: bool
    daily: tuple[DailyProjection, ...]
    checkpoints: tuple[WeightCheckpoint, ...]
    final_weight_kg: float
    change_kg: float
    goal_weight_kg: float | None
    goal_tolerance_kg: float
    goal_gap_kg: float | None  # Projected final weight minus goal.
    goal_status: str
    validation_status: str = "numerical_checks_only_not_clinically_validated"


def _number(name, value, *, allow_zero=False):
    if isinstance(value, bool) or not isinstance(value, Real) or not isfinite(value):
        raise ValueError(f"{name} must be a finite number, not a boolean or string")
    if value < 0 or (value == 0 and not allow_zero):
        raise ValueError(f"{name} must be {'nonnegative' if allow_zero else 'positive'}")
    return float(value)


def _validate_request(profile, pattern_days, *, horizon_days, repeat_pattern,
                      goal_weight_kg, goal_tolerance_kg, parameters):
    """Check forecast settings before an optimizer call or a standalone projection."""
    if not isinstance(profile, WeightProfile) or not isinstance(parameters, EnergyParameters):
        raise ValueError("Use WeightProfile and EnergyParameters instances")
    if isinstance(profile.age_years, bool) or not isinstance(profile.age_years, int) or profile.age_years < 18:
        raise ValueError("This adult-only research scenario requires age_years >= 18")
    if type(profile.pregnant) is not bool or type(profile.breastfeeding) is not bool:
        raise ValueError("Pregnancy and breastfeeding eligibility must be explicit booleans")
    if profile.pregnant or profile.breastfeeding:
        raise ValueError("Pregnancy and breastfeeding are outside this research model's scope")
    if isinstance(horizon_days, bool) or not isinstance(horizon_days, int) or not 1 <= horizon_days <= 56:
        raise ValueError("horizon_days must be an integer from 1 through 56")
    if type(repeat_pattern) is not bool:
        raise ValueError("repeat_pattern must be a boolean")
    if type(pattern_days) is not int or not 1 <= pattern_days <= horizon_days:
        raise ValueError("Provide 1..horizon_days calorie values; extra days are not silently discarded")
    if pattern_days != horizon_days and not repeat_pattern:
        raise ValueError("A shorter menu requires explicit repeat_pattern=True")
    initial = _number("initial_weight_kg", profile.initial_weight_kg)
    baseline = _number("baseline_tdee_kcal_day", profile.baseline_tdee_kcal_day)
    rho = _number("energy_density_kcal_kg", parameters.energy_density_kcal_kg)
    sensitivity = _number("expenditure_sensitivity_kcal_day_kg", parameters.expenditure_sensitivity_kcal_day_kg, allow_zero=True)
    tolerance = _number("goal_tolerance_kg", goal_tolerance_kg, allow_zero=True)
    goal = None if goal_weight_kg is None else _number("goal_weight_kg", goal_weight_kg)
    if not isfinite(sensitivity / rho):
        raise ValueError("Parameter ratio exceeds numerical limits")
    return initial, baseline, rho, sensitivity, tolerance, goal


def forecast_weight(
    profile: WeightProfile,
    daily_calories_kcal: Sequence[float],
    *,
    horizon_days: int = 56,
    repeat_pattern: bool = False,
    goal_weight_kg: float | None = None,
    goal_tolerance_kg: float = 0.5,
    parameters: EnergyParameters = EnergyParameters(),
) -> WeightForecast:
    """Project weight using actual daily menu energy and caller-supplied TDEE.

    Daily intake is piecewise constant. Expenditure is E(w)=TDEE0+k*(w-w0).
    Integrate rho*dw/dt=intake-E(w) exactly within each one-day interval.
    Setting k=0 gives the constant-TDEE linear reference, not a clinical model.
    No calorie targets, menus, medication or optimizer calls are produced here.
    """
    if isinstance(daily_calories_kcal, (str, bytes)) or not isinstance(daily_calories_kcal, Sequence):
        raise ValueError("daily_calories_kcal must be an ordered list or tuple")
    initial, baseline, rho, sensitivity, tolerance, goal = _validate_request(
        profile, len(daily_calories_kcal), horizon_days=horizon_days, repeat_pattern=repeat_pattern,
        goal_weight_kg=goal_weight_kg, goal_tolerance_kg=goal_tolerance_kg, parameters=parameters,
    )
    pattern = tuple(_number("daily calories", value, allow_zero=True) for value in daily_calories_kcal)
    response = -expm1(-sensitivity / rho) / sensitivity if sensitivity else 1.0 / rho
    daily = []
    checkpoints = [WeightCheckpoint(0, initial)]
    weight = initial
    for day in range(1, horizon_days + 1):
        intake = pattern[(day - 1) % len(pattern)]
        opening_expenditure = baseline + sensitivity * (weight - initial)
        if not isfinite(opening_expenditure) or opening_expenditure <= 0:
            raise ValueError(f"Nonpositive/nonfinite expenditure on day {day}; model assumptions fail")
        change = (intake - opening_expenditure) * response
        closing_weight = weight + change
        closing_expenditure = baseline + sensitivity * (closing_weight - initial)
        mean_expenditure = intake - rho * change
        if (not all(isfinite(v) for v in [closing_weight, closing_expenditure, mean_expenditure])
                or min(closing_weight, closing_expenditure, mean_expenditure) <= 0):
            raise ValueError(f"Nonphysical/nonfinite projection on day {day}; no clamping is applied")
        daily.append(DailyProjection(day, intake, mean_expenditure, rho * change, closing_weight))
        weight = closing_weight
        if day % 7 == 0 or day == horizon_days:
            checkpoints.append(WeightCheckpoint(day, weight))
    gap = None if goal is None else weight - goal
    status = "not_requested" if gap is None else (
        "within_tolerance" if abs(gap) <= tolerance else "above_goal" if gap > 0 else "below_goal")
    normalized_parameters = EnergyParameters(rho, sensitivity)
    return WeightForecast(
        "constant_tdee_reference_v1" if sensitivity == 0 else "linearized_energy_balance_v1",
        normalized_parameters, initial, baseline, horizon_days, len(pattern), len(pattern) < horizon_days,
        tuple(daily), tuple(checkpoints), weight, weight - initial, goal, tolerance, gap, status,
    )
