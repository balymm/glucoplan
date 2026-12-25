# api

**Owner:** shared (see `CODEOWNERS`)

The FastAPI app exposes `GET /health`, `POST /weight-forecast`, `POST /plan`,
`POST /glucose-response` and `POST /risk` (M1, only when the screening module and its packages
are installed). The planned `/recommend` route is a separate task.

## Docker configuration

From the repository root, build and start the planning API.

```sh
docker build -f Dockerfile.weight -t glucoplan-weight .
docker run --rm -p 127.0.0.1:18000:8000 glucoplan-weight
```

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
Without the model file, or in an image without the ML packages (such as
`Dockerfile.weight`), the route answers 503 and the other routes keep working.

```json
{"profile": {"age": 55, "female": true, "bmi": 31, "a1c": 6.8},
 "meals": [{"carbs_g": 60, "protein_g": 25, "fat_g": 15, "fiber_g": 5, "meal_type": "lunch", "hour": 13}]}
```

To use M3 inside `/plan`, fill every recipe's `glucose_peak` first with
`glucoplan.body_response.recipes.fill_glucose_peaks` (fill all recipes, not some:
M3 values and the carbs fallback have different units).

## Risk screening (M1)

`/health` checks liveness. When the screening module is installed, `/risk`
returns 503 if the frozen artifacts are missing or fail integrity checks.

From the repository root, install final development/API tools into the Python 3.13 model environment:

```powershell
uv pip install --python .venv-models/Scripts/python.exe -r src/glucoplan/screening/requirements-final.txt
.\.venv-models\Scripts\python.exe -m uvicorn glucoplan.api.main:app --app-dir src --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000/docs` for the request schema. In another PowerShell terminal, send the synthetic [example request](../../../examples/m1_risk_request.json):

```powershell
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/risk -ContentType application/json -Body (Get-Content -Raw examples/m1_risk_request.json)
```

The example is invented and is not a nutrition recommendation or real patient record. The application does not persist request bodies or retrain models on requests.

Required fields are age (20+), source-coded sex (integer 1 or 2), positive finite height/weight/waist, and explicit eligibility answers. Height is cm, weight kg, waist cm. BMI is computed identically to training and age is capped at 80. Known diabetes, reported insulin/diabetic-pill treatment, pregnancy, unresolved eligibility, invalid categories, unknown extra fields and malformed/nonfinite numbers are rejected with 422. For sex code 2, pregnancy status must be `not_pregnant`; for code 1 it must be `not_applicable`. Known prediabetes alone does not mean `known_diabetes=true`.

Additional questionnaire inputs can be omitted: `hypertension_history` is boolean; `cigarette_status` is `below_100_lifetime`, `former` or `current`; sitting time is minutes/day in [0,1440). The first smoking category is fewer than 100 lifetime cigarettes, not a guarantee of never having smoked or no other tobacco use.

Diet values must be all six nonnegative previous-day totals plus `diet_recall_reliable=true`; a partial or unreliable submitted set is rejected. All six can be omitted, in which case the extended model uses its saved missing-input preprocessing. Zero intake is accepted when reported reliably. Do not submit proposed-meal nutrients instead of the previous-day recall used for training.

`model_variant=auto` (default) chooses compact when all nine additional fields are absent, otherwise extended. Explicit `compact` or `extended` overrides that routing. The response names the variant and calibration, lists missing/imputed inputs and range warnings, and returns the frozen threshold and probability of current HbA1c >=5.7%. Range warnings compare inputs to development ranges; they are not clinical validity limits. The positive screen is not a diagnosis or a prediction of future disease.

Models load from `data/processed/m1/final/` and are verified against `freeze.json`. They are development-fit sklearn pipelines with no request-time learning. Keep artifacts local and use the model card's interpretation limits; overall recall is very different across age groups. Test data is not used by the API.

### Docker for M1

With Docker installed and frozen artifacts available locally:

```powershell
docker compose -f compose.m1.yaml up --build
```

The Compose service retains its original name `m1` and serves all
routes on localhost port 8000; `/glucose-response` answers 503 there, because the image has no M3 packages. It mounts the final M1 model directory read-only.
The image installs the pinned [screening runtime](../screening/requirements-api.txt)
and PuLP 2.9.0 with CBC. The interactive schema is at
[localhost:8000/docs](http://127.0.0.1:8000/docs).

If this terminal cannot find `docker` after installing Docker Desktop, open a new terminal or use this session's verified Windows path:

```powershell
& "$env:LOCALAPPDATA\Programs\DockerDesktop\resources\bin\docker.exe" compose -f compose.m1.yaml ps
```

Stop this local service when finished with `docker compose -f compose.m1.yaml stop`.
