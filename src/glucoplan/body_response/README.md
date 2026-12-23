# body_response (M3, M2): glucose response

**Owner:** Kospan Kamazhay

- **M3 (MVP):** predicts post-meal glucose rise and AUC from meal macros, profile, pre-meal glucose and activity. Trained on CGMacros, tested on BIG IDEAs. Baselines: mean, Linear Regression, the authors' XGBoost (reproduced, target r ≈ 0.64), then our tuned model. Leave-one-person-out CV.
- **M2 (stretch):** clustering of meals or people by glucose-response shape.

## Files

| File | What it does |
|---|---|
| `data.py` | Loads CGMacros (`CGMacros-XXX/CGMacros-XXX.csv` + `bio.csv`) into CGM, meals and bio tables; cleans meal labels (`Breakfast`, `snack 1` → `breakfast`, `snack`) |
| `targets.py` | Per meal: baseline, `rise`, `iauc`, `auc` over 2 h, plus pre-meal context (glucose trend, activity, previous meal) |
| `features.py` | Joins the person profile, adds derived features, defines feature groups for the ablation and the features shared with BIG IDEAs |
| `evaluate.py` | Leave-one-person-out evaluation: mean, linear (carbs only), ridge (all), XGBoost (all); ablation by feature group |
| `model.py` | Trains the final model; `predict_response(model, meal, profile)` for the optimizer and API |
| `big_ideas.py` | Loads BIG IDEAs (Dexcom + food log + demographics) into the CGMacros table format; estimates missing fat from energy |
| `external.py` | External test: trains on CGMacros (Dexcom, shared features), tests once on BIG IDEAs |
| `recipes.py` | Hand-off to the optimizer: `fill_glucose_peaks(model, recipes, profile)` sets `Recipe.glucose_peak` for every recipe |
| `run.py` | Runs everything from the command line |
| `synthetic.py` | Fake data in the CGMacros layout for tests and a dry run (never report its numbers) |

Notebook: `notebooks/kamazhay/01_m3_cgmacros_baseline.ipynb` (EDA, results, ablation, notes for the report).

## How to run

1. Download CGMacros 1.0.0 from PhysioNet into `data/raw/cgmacros/` (not committed).
2. From the repo root:

```bash
PYTHONPATH=src python -m glucoplan.body_response.run --data data/raw/cgmacros
# Dexcom sensor and the rise target:
PYTHONPATH=src python -m glucoplan.body_response.run --sensor dexcom --target rise
```

Outputs go to `data/processed/m3/`, and the model to `models/m3_<target>_<sensor>.joblib` (neither is committed).

Tests: `PYTHONPATH=src pytest tests/test_body_response.py`

## Decisions

- **Split by person** (LeaveOneGroupOut on `subject`); imputation and scaling are fitted inside each fold.
- **Default sensor: Libre** (the CGMacros authors' main sensor). Use `--sensor dexcom` for the BIG IDEAs comparison, because BIG IDEAs only has Dexcom.
- **Baseline glucose** is the interpolated value at the meal time; a real reading must exist within 20 min before the meal and the curve must cover ≥ 80% of the 2-hour window.
- **Only pre-meal information is used as features.** `next_meal_within` (another meal within 2 h) looks into the future, so it is only used for filtering (`--drop-overlapping`).
- The all-features linear baseline uses **ridge** regression, because plain least squares is unstable with ~26 correlated features.
- The mean model has no correlation in the table: its LOPO prediction only changes because the left-out person changes.

## Results (real data, 23 Dec 2026)

CGMacros 1.0.0, Libre, 1,659 usable meals from 45 people, leave-one-person-out:

| Model | iAUC r | iAUC MAE (mg/dL·min) | rise r | rise MAE (mg/dL) | within-person r (iAUC) |
|---|---|---|---|---|---|
| Mean | – | 2,065 | – | 27.5 | – |
| Linear regression, carbs only | 0.162 | 2,002 | 0.171 | 26.6 | 0.308 |
| Ridge, all features | 0.397 | 1,858 | 0.514 | 23.4 | 0.508 |
| XGBoost, all features | **0.588** | **1,574** | **0.639** | **20.4** | **0.668** |

Ablation (XGBoost, iAUC r): meal 0.377 → + time 0.347 → + person 0.531 → + state before the meal 0.588.

External test, Dexcom, shared features (`python -m glucoplan.body_response.external`):

| Evaluation | People | Meals | iAUC r | rise r | within-person r (iAUC) |
|---|---|---|---|---|---|
| CGMacros, leave-one-person-out | 45 | 1,628 | 0.547 | 0.576 | 0.560 |
| BIG IDEAs, trained on CGMacros | 12 | 540 | 0.267 | 0.299 | 0.458 |
| BIG IDEAs, carbs-only line from CGMacros | 12 | 540 | 0.389 | 0.394 | 0.366 |

BIG IDEAs is v1.1.2 (the version mirrored on PhysioNet's open S3 bucket). Four participants (007, 013, 015, 016) have food-log dates that do not overlap their Dexcom dates, so 12 of 16 are scored. 14.6% of BIG IDEAs meals have fat estimated from energy. The model ranks one person's meals reasonably well on new people (within-person r 0.46) but its absolute level does not transfer (R² < 0), so in the plan M3 is used to rank recipes for one person, not as a clinical number.

## Models

`run.py` saves (not committed; share the files directly):

- `models/m3_iauc_libre.joblib`: **plan-time model** (meal + time + person, LOPO r 0.531). Used by the optimizer (`run_plan --m3`) and `/glucose-response`, because a planned meal has no pre-meal glucose or activity.
- `models/m3_iauc_libre_full.joblib`: all features (LOPO r 0.588), for analysis.
- `models/m3_rise_libre*.joblib`: the same for the rise target.

Trained with xgboost 3.4.1, scikit-learn 1.9.1, pandas 3, Python 3.13; load them with the same major versions.
