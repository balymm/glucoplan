"""HTTP inputs for weight projections and constrained meal planning."""
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException
from pulp import PulpSolverError
from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..optimizer import Recipe, Targets
from ..weight_forecast import EnergyParameters, WeightForecast, WeightProfile, forecast_weight
from ..weight_forecast.feedback import FeedbackResult, plan_with_feedback

router = APIRouter(tags=["Weight forecast and planning"])
Nonnegative = Annotated[float, Field(ge=0)]
Positive = Annotated[float, Field(gt=0)]
Macro = Literal["protein_g", "fat_g", "carbs_g"]
Limits = Annotated[list[Nonnegative], Field(min_length=2, max_length=2)]


class StrictInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class ProfileInput(StrictInput):
    initial_weight_kg: Positive
    baseline_tdee_kcal_day: Positive
    age_years: int = Field(ge=18)
    pregnant: bool
    breastfeeding: bool


class ParameterInput(StrictInput):
    energy_density_kcal_kg: Positive = 7700
    expenditure_sensitivity_kcal_day_kg: Nonnegative = 22


class ProjectionInput(StrictInput):
    profile: ProfileInput
    horizon_days: int = Field(default=56, ge=1, le=56)
    repeat_pattern: bool = False
    goal_weight_kg: Positive | None = None
    goal_tolerance_kg: Nonnegative = 0.5
    parameters: ParameterInput = Field(default_factory=ParameterInput)

    def projection_args(self):
        return dict(profile=WeightProfile(**self.profile.model_dump()),
                    parameters=EnergyParameters(**self.parameters.model_dump()),
                    horizon_days=self.horizon_days, repeat_pattern=self.repeat_pattern,
                    goal_weight_kg=self.goal_weight_kg, goal_tolerance_kg=self.goal_tolerance_kg)


class ForecastRequest(ProjectionInput):
    daily_calories_kcal: list[Nonnegative] = Field(min_length=1, max_length=56)


class RecipeInput(StrictInput):
    recipe_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    kcal: Nonnegative
    protein_g: Nonnegative
    fat_g: Nonnegative
    carbs_g: Nonnegative
    cost_kzt: Nonnegative
    accepted: bool = True
    glucose_peak: float | None = None


class TargetInput(StrictInput):
    days: int = Field(ge=1, le=56)
    budget_kzt: Nonnegative
    kcal_per_day: Positive
    kcal_tolerance: Nonnegative = 50
    macro_limits: dict[Macro, Limits] = Field(default_factory=dict)
    max_uses: int = Field(default=2, ge=1)

    @model_validator(mode="after")
    def check_limits(self):
        if any(low > high for low, high in self.macro_limits.values()):
            raise ValueError("Macro limits must be ordered from minimum to maximum")
        return self


class PlanRequest(ProjectionInput):
    recipes: list[RecipeInput] = Field(min_length=1)
    targets: TargetInput
    min_target_kcal_day: Positive
    max_target_kcal_day: Positive
    step_kcal_day: float = Field(default=100, ge=100, le=200)


@router.post("/weight-forecast")
def project_weight(request: ForecastRequest) -> WeightForecast:
    """Project a daily calorie sequence. Explicitly enable repetition for short menus."""
    try:
        return forecast_weight(daily_calories_kcal=request.daily_calories_kcal,
                               **request.projection_args())
    except (ValueError, OverflowError) as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/plan")
def project_plan(request: PlanRequest) -> FeedbackResult:
    """Optimize up to six times. Inspect stop_reason and the selected forecast's goal_status."""
    targets = request.targets.model_dump()
    targets["macro_limits"] = {name: tuple(pair) for name, pair in request.targets.macro_limits.items()}
    try:
        return plan_with_feedback(
            recipes=[Recipe(**recipe.model_dump()) for recipe in request.recipes],
            targets=Targets(**targets),
            min_target_kcal_day=request.min_target_kcal_day,
            max_target_kcal_day=request.max_target_kcal_day,
            step_kcal_day=request.step_kcal_day,
            **request.projection_args(),
        )
    except (ValueError, OverflowError) as exc:
        raise HTTPException(422, str(exc)) from exc
    except (PulpSolverError, OSError) as exc:
        raise HTTPException(503, "Meal optimizer unavailable") from exc
