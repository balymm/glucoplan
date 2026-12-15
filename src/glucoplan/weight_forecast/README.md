# Weight forecast — W2-T3

Ospanov Dayan · W2-T3

This module computes deterministic energy-balance scenarios without a training dataset.
Tests check numerical behavior and optimizer integration. Accuracy against observed
human weight changes remains unknown.

## Stage 1: finalized contract

Entry point: `glucoplan.weight_forecast.forecast_weight`.

| Input | Units and rules |
| --- | --- |
| `profile.initial_weight_kg` | Finite, positive starting weight in kg |
| `profile.baseline_tdee_kcal_day` | Finite, positive estimated total daily energy expenditure at the starting weight, kcal/day; supplied by the caller |
| `profile.age_years` | Integer, at least 18; eligibility only, not a formula feature |
| `profile.pregnant`, `profile.breastfeeding` | Explicit booleans; both must be false for this module's scope |
| `daily_calories_kcal` | Nonempty ordered sequence of actual daily menu energy, kcal/day; finite and nonnegative |
| `horizon_days` | Integer 1–56, default 56 (eight weeks) |
| `repeat_pattern` | Default false. A shorter sequence requires true and repeats cyclically, preserving order |
| `goal_weight_kg` | Optional finite, positive goal in kg; comparison only |
| `goal_tolerance_kg` | Finite, nonnegative tolerance, default 0.5 kg; a project comparison criterion |
| `parameters.energy_density_kcal_kg` | Positive energy density `rho`, default 7700 kcal/kg |
| `parameters.expenditure_sensitivity_kcal_day_kg` | Nonnegative expenditure slope `k`, default 22 kcal/day/kg; zero selects the constant-TDEE reference |

No sex, height or activity multiplier is required because this function receives
an existing TDEE estimate. Estimating TDEE is a separate caller responsibility.
Missing required arguments raise `TypeError`; invalid values raise `ValueError`.
Booleans as numbers, strings, NaN/infinity, invalid lengths and out-of-scope
profiles are rejected. Extra days are not silently truncated. Inputs are not mutated.

Zero intake is accepted for arithmetic scenario testing only. This function
does not prescribe an intake or establish nutritional safety. The feedback
controller receives calorie target bounds from its caller.

| Output | Meaning |
| --- | --- |
| `daily` | One record per day: intake, mean expenditure, net energy balance and end-of-day weight |
| `checkpoints` | Starting weight at day 0, every seventh day, and the final day if it is a partial week |
| `final_weight_kg`, `change_kg` | Final weight and signed change from the starting weight |
| `goal_gap_kg` | Final weight minus goal, or null without a goal |
| `goal_status` | `not_requested`, `within_tolerance`, `above_goal` or `below_goal` |
| `model_version`, `parameters` | Formula variant and coefficients actually used |
| `horizon_days`, `input_pattern_days`, `pattern_repeated` | Horizon and explicit menu-repetition metadata |
| `validation_status` | `numerical_checks_only_not_clinically_validated` |

The result also echoes starting weight, baseline TDEE, goal and tolerance.
Daily energy balance is intake minus mean expenditure: a negative value means
weight loss in the model. Goal comparison uses `abs(goal_gap_kg) <= tolerance`.
The goal never changes the trajectory. Results are frozen dataclasses and can
be converted to JSON with `dataclasses.asdict`.

## Stage 2: implemented formula

For starting weight `w0`, supplied expenditure `TDEE0`, and weight `w`:

```text
E(w) = TDEE0 + k * (w - w0)
rho * dw/dt = I(day) - E(w)
```

Daily intake is constant within each modeled day. The implementation integrates
that day's equation exactly. For opening weight `w`:

```text
delta_w = (I - E(w)) * (1 - exp(-k/rho)) / k     when k > 0
delta_w = (I - TDEE0) / rho                      when k = 0
w_next = w + delta_w
mean_daily_expenditure = I - rho * delta_w
```

`expm1` keeps the calculation stable near zero slope. Nonpositive/nonfinite weight
or expenditure causes an error rather than clipping the trajectory.
No target adjustment or optimizer invocation occurs here.

The default `rho=7700` and `k=22` are configurable demonstration assumptions,
not individually fitted or clinically validated coefficients. The linearized
variant only represents expenditure changing with modeled mass. It does not
reproduce the NIH/Hall model, distinguish fat and lean tissue, or capture water
changes, metabolic adaptation beyond this slope, adherence or changing activity.
The `k=0` variant is an arithmetic reference for comparison.

NIDDK explains why constant-deficit arithmetic can overestimate long-term weight
loss as energy expenditure changes; that motivates including the slope, without
establishing accuracy for this simplified implementation:
[NIH Body Weight Planner explanation](https://www.niddk.nih.gov/health-information/professionals/diabetes-discoveries-practice/nih-body-weight-planner).
Our adult-only scope and pregnancy/breastfeeding exclusions follow the scope
described for the [NIDDK Body Weight Planner](https://www.niddk.nih.gov/health-information/weight-management/body-weight-planner).
These references do not validate our coefficients or forecasts.

### Example

```python
from dataclasses import asdict
from glucoplan.weight_forecast import WeightProfile, forecast_weight

profile = WeightProfile(80, 2300, 35, pregnant=False, breastfeeding=False)
result = forecast_weight(profile, [1800] * 7, repeat_pattern=True, goal_weight_kg=77)
payload = asdict(result)
```

Synthetic scenarios at 80 kg, supplied TDEE 2300 kcal/day, over 56 days:

| Daily intake | Default model final weight | Modeled change |
| --- | --- | --- |
| 1800 kcal | 76.640 kg | -3.360 kg |
| 2300 kcal | 80.000 kg | 0.000 kg |
| 2800 kcal | 83.360 kg | +3.360 kg |

For the 1800 kcal scenario, the constant-TDEE reference gives 76.364 kg.
These are formula outputs, not promises of observed outcomes.

### Validation

From the repository root, with its Python environment activated:

```powershell
$env:PYTHONPATH = (Join-Path (Get-Location) 'src')
python -m pytest tests/test_weight_forecast.py -q
```

The 41 tests cover maintenance, deficit/surplus, independent analytical
solutions, energy conservation, explicit menu repetition, weekly checkpoints,
goal comparisons, JSON serialization and invalid/nonphysical inputs.
Real-world MAE/RMSE and personal calibration remain unevaluated.

## Stage 3. Project a menu

In [feedback.py](feedback.py), `daily_menu_calories(plan, recipes)` looks up
each selected recipe ID and sums one portion per meal in day order. The
[optimizer](../optimizer/plan.py) allows a tolerance around the requested
target. A menu with 450, 650 and 680 kcal contributes 1,780 kcal even when
the target is 1,800. Only `Optimal` plans supply totals. Missing meals,
duplicate IDs and unknown or unaccepted selections raise `ValueError`.

Pass the totals to `forecast_weight` or use the controller below. Explicit
repetition extends the projection only. Cost and variety constraints still
refer to the original menu period.

## Stage 4. Adjust the target and rebuild the menu

This synthetic example uses the project's PuLP dependency (`pulp<3`).

```python
from glucoplan.optimizer import Recipe, Targets
from glucoplan.weight_forecast import WeightProfile
from glucoplan.weight_forecast.feedback import plan_with_feedback

recipes = [Recipe(str(k), str(k), k, 20, 15, 40, 100) for k in (500, 600, 700)]
targets = Targets(days=1, budget_kzt=300, kcal_per_day=1800, kcal_tolerance=0, max_uses=3)
result = plan_with_feedback(
    WeightProfile(80, 1800, 35, False, False), recipes, targets,
    min_target_kcal_day=1500, max_target_kcal_day=2100,
    repeat_pattern=True, goal_weight_kg=79.3, goal_tolerance_kg=0.05,
)
print(result.stop_reason, result.selected_attempt, result.forecast.final_weight_kg)
```

The first menu projects 80 kg. The second uses 1,700 kcal/day and projects
about 79.33 kg. Both runs start from the same profile. Only `kcal_per_day`
changes between optimizer calls. Budget, macro limits, eligible recipes,
variety rules and the optimizer's calorie tolerance stay fixed.

The caller's bounds apply to the requested target. Achieved menu totals can
differ by `Targets.kcal_tolerance`. The default step is 100 kcal/day. A step
of up to 200 may shorten at a bound if at least 100 remains available.

| `stop_reason` | Meaning |
| --- | --- |
| `not_requested`, `within_tolerance` | No goal was provided or the projected gap is acceptable |
| `target_bound`, `oscillation` | The next step would be too small or revisit a target |
| `no_accepted_recipes` | No eligible recipe was available before solving |
| `infeasible`, `optimizer_failed` | The solver returned Infeasible or another non-optimal status |
| `retry_limit` | The initial solve and five retries exhausted the attempt budget |

`attempts` records every requested target, solver status and available gap.
`selected_attempt` identifies the returned menu and forecast, counting from
one. It selects the smallest absolute gap, keeping the earliest tie. A failed
retry has no gap. If no solve succeeded, the plan, forecast and selected
attempt are all `None`. Feedback uses projections only, without weigh-ins.

Run the [feedback checks](../../../tests/test_weight_feedback.py) with the
standalone model and optimizer tests from the repository root.

```powershell
$env:PYTHONPATH = (Join-Path (Get-Location) 'src')
python -m pytest -q tests/test_weight_forecast.py tests/test_weight_feedback.py tests/test_optimizer_plan.py
```

## Stage 5. Verify the complete loop

The forecast, feedback and optimizer suites cover 71 cases, including two exact tolerance boundaries, eight repetitions
of a variable week and a budget, eligibility, macro and variety audit on three PuLP solves.

## Stage 6. Call the API

Use [the HTTP examples](../api/README.md#weight-forecast-and-planning) for
`POST /weight-forecast` and `POST /plan`. The same 12 route checks passed in
process and against the local Docker service.
