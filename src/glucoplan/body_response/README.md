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
