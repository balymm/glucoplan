# api

**Owner:** shared (see `CODEOWNERS`)

The FastAPI app exposes `GET /health`, `POST /weight-forecast`, `POST /plan` and `POST /glucose-response`.
The planned `/risk` and `/recommend` routes are separate tasks.

## Docker configuration

From the repository root, build and start the planning API.

```powershell
docker build -f Dockerfile.weight -t glucoplan-weight .
docker run --rm -p 127.0.0.1:18000:8000 -v "${PWD}\models:/app/models" glucoplan-weight
```

The M3 model file is git-ignored, so it is mounted from `models/` at run time
rather than copied into the image. Without it, `/glucose-response` answers 503.

Open [the interactive API docs](http://127.0.0.1:18000/docs).

## Weight forecast and planning

To run without Docker, install the project requirements and start
`python -m uvicorn glucoplan.api.main:app --app-dir src --host 127.0.0.1 --port 18000`.

Run the synthetic [forecast](../../../examples/weight_forecast_request.json)
and [planning](../../../examples/plan_request.json) requests from the repository root.

```powershell
$api = 'http://127.0.0.1:18000'
$series = Get-Content -Raw examples/weight_forecast_request.json
$forecast = Invoke-RestMethod -Method Post -Uri "$api/weight-forecast" -ContentType application/json -Body $series
$forecast | Select-Object final_weight_kg, goal_status, validation_status

$menu = Get-Content -Raw examples/plan_request.json
$result = Invoke-RestMethod -Method Post -Uri "$api/plan" -ContentType application/json -Body $menu
$result | Select-Object selected_attempt, stop_reason
$result.attempts
```

Both routes accept a profile with estimated daily expenditure, a horizon of
1–56 days and an optional goal. Set `repeat_pattern` to true to repeat a
shorter sequence. Each projection includes daily weights, checkpoints, a
signed goal gap and `validation_status` equal to
`numerical_checks_only_not_clinically_validated`. See the
[forecast contract](../weight_forecast/README.md) for units and assumptions.

For `/plan`, supply the recipe catalog, menu constraints and calorie target
bounds. The optimizer uses the provided glucose peak for each recipe or falls
back to carbohydrate grams. The controller makes at most six calls. Read
`stop_reason` for the last decision and `forecast.goal_status` for the
selected menu. A failed retry may leave an earlier feasible menu selected.

Each row below starts from the original example file. Response excerpts omit
the daily trajectory and round weights to two decimals.

| Request | HTTP | Selected response fields |
| --- | --- | --- |
| Forecast example | 200 | `final_weight_kg=76.64`, `goal_status=within_tolerance` |
| Plan example | 200 | `selected_attempt=2`, `stop_reason=within_tolerance`, `forecast.final_weight_kg=79.33` |
| Plan with `min_target_kcal_day=1800` | 200 | `stop_reason=target_bound`, `plan.status=Optimal`, `forecast.goal_status=above_goal` |
| Plan with `targets.budget_kzt=299` | 200 | `stop_reason=infeasible`, `plan=null`, `forecast=null` |
| Plan with `step_kcal_day=201` | 422 | `detail` identifies the invalid step |
| Forecast with `repeat_pattern=false` for the seven supplied days | 422 | `detail` explains that repetition must be explicit |

An unavailable solver executable returns HTTP 503. An infeasible menu is a
completed optimization outcome. An invalid request returns HTTP 422.

To reproduce the [12 API checks](../../../tests/test_weight_api.py) with the
activated project environment, start the container and run the following.

```powershell
$env:PYTHONPATH = (Join-Path (Get-Location) 'src')
python -m pytest -q tests/test_weight_api.py
$env:GLUCOPLAN_TEST_DOCKER = '1'
try {
    python -m pytest -q tests/test_weight_api.py
} finally {
    Remove-Item Env:GLUCOPLAN_TEST_DOCKER
}
```

## Glucose response (M3)

`POST /glucose-response` returns the predicted 2-hour glucose response (iAUC in
mg/dL·min, or rise in mg/dL, depending on the trained model) for each meal, for one
person. The model is read from `GLUCOPLAN_M3_MODEL` (default
`models/m3_iauc_libre.joblib`, written by `python -m glucoplan.body_response.run`).
Without the model file the route answers 503 and the other routes keep working.
`Dockerfile.weight` includes the ML packages, so mount `models/` into the
container as shown in Docker configuration.

```json
{"profile": {"age": 55, "female": true, "bmi": 31, "a1c": 6.8},
 "meals": [{"carbs_g": 60, "protein_g": 25, "fat_g": 15, "fiber_g": 5, "meal_type": "lunch", "hour": 13}]}
```

To use M3 inside `/plan`, fill every recipe's `glucose_peak` first with
`glucoplan.body_response.recipes.fill_glucose_peaks` (fill all recipes, not some:
M3 values and the carbs fallback have different units).
