# M1 Stage 5 model comparison

Scope: this report covers the original four-feature experiment. The broader approved survey/diet comparison and its implications for final selection are in [M1_EXTENDED_FEATURES_REPORT.md](M1_EXTENDED_FEATURES_REPORT.md). The compact artifact below remains preserved; it is not automatically the final model for the extended study.

Owner: Ospanov Dayan

Completed: 8 December 2026

Four requested tree families were compared using the same four profile features and the fixed development cohort. The existing simplicity rule selects Logistic Regression. CatBoost has a slightly higher mean fold AP, but the difference is below the predefined 0.01 margin. No reserved test predictions were generated.

## Features and training

Every model uses **age capped at 80, source-recorded sex, unrounded BMI, and waist circumference**. No laboratory result, diagnosis, medication, ID, release, or sample weight enters the predictor matrix. Height and weight enter only through BMI. Diet and questionnaire extensions remain a separate future experiment.

Random Forest, LightGBM and XGBoost split the binary sex code directly. CatBoost receives sex as an explicit categorical feature. The trees require no scaling or imputation. Logistic Regression scales numeric inputs and one-hot encodes sex inside training folds. SMOTENC Logistic Regression scales before synthesis, preserves one categorical sex column during synthesis, and encodes it afterwards. Validation participants are never synthesized or resampled.

Each tree family receives three predefined settings, three release/label-stratified inner folds and five saved outer folds: 45 inner candidate fits per family, plus refits. This is a compact comparison budget, not exhaustive optimization or a guarantee that wall-clock training effort is equal. Outer validation participants cannot influence inner tuning. Fixed seeds and two estimator threads keep the run reproducible and modest.

Candidate settings:

| Family | Shared settings | Three alternatives |
|---|---|---|
| Random Forest | 150 trees, min leaf 20 | depth 5; depth 10; depth 5 plus balanced classes |
| LightGBM | 150 trees, learning rate 0.05, minimum child samples 40 | 7 leaves; 15 leaves; 7 leaves plus balanced classes |
| XGBoost | 150 trees, learning rate 0.05, histogram method, min child weight 10 | depth 2; depth 4; depth 2 plus positive-class weight 2 |
| CatBoost | 150 iterations, learning rate 0.05, L2 leaf regularization 5 | depth 3; depth 5; depth 3 plus balanced classes |

XGBoost's weight of 2 is prespecified rather than estimated from validation labels. The supplementary SMOTENC Logistic Regression keeps C=1 for comparison with Stage 4 standard/balanced Logistic Regression; it is not another tuned tree family. The [evaluation protocol](../../src/glucoplan/screening/EVALUATION_PROTOCOL.md) records the Stage 5 additions and selection rules.

## Development results

| Model | Mean outer-fold AP | Pooled OOF AP | Pooled ROC-AUC | Brier score |
|---|---|---|---|---|
| logistic | 0.5199 | 0.5175 | 0.7221 | 0.193628 |
| random_forest | 0.5273 | 0.5027 | 0.7067 | 0.204729 |
| lightgbm | 0.5219 | 0.5145 | 0.7105 | 0.209407 |
| xgboost | 0.5283 | 0.5082 | 0.7070 | 0.200718 |
| catboost | 0.5289 | 0.5046 | 0.7086 | 0.204779 |
| logistic_smote | 0.5195 | 0.5172 | 0.7221 | 0.213655 |
| logistic_sigmoid | Calibration assessed separately | 0.5176 | 0.7222 | 0.193602 |

The primary selection metric is **mean outer-fold AP**. CatBoost's 0.5289 exceeds Logistic Regression's 0.5199 by approximately 0.0091; this falls within the predefined 0.01 simplicity margin. Logistic Regression is therefore retained. This margin is a pragmatic decision rule, not proof of statistical equivalence.

Pooled OOF AP can differ from mean fold AP because it ranks scores across participants predicted by different fitted models. Tree class-weight choices and score scales vary across folds. Do not substitute the pooled metric for the declared selection statistic or claim that every tree lost on every metric. The conditional paired-bootstrap AP differences in the notebook concern pooled AP, not the mean-fold selection statistic.

No conclusion is supported that tree models can never improve. This compares a small candidate set on four inputs.

## Calibration, imbalance and frozen recipe

SMOTENC did not materially improve ranking over the existing Logistic Regression baseline. Its probability accuracy is worse than standard Logistic Regression in this experiment, similar to the class-weight result in Stage 4. Full counts, confusion matrices, fixed-0.5 comparisons and selected-cutoff metrics are saved.

Sigmoid calibration was tested only for the selected family, with three calibration folds inside each outer training fold. The development rule adopts it because Brier score decreases slightly while AP is preserved. The Brier decrease is only about **0.000026**; this is not persuasive evidence of a practical or clinical improvement. Bin counts are shown alongside the reliability curve, because sparse probability tails are unstable.

Frozen development-fit recipe:

- Family: Logistic Regression, C=1, L2 regularization, complete inputs.
- Calibration: three-fold sigmoid-calibrated ensemble, with each component trained without its calibration-validation participants.
- Screening threshold: 0.27267156, selected from development OOF predictions.
- Development recall about 80.0%, precision 45.7%, specificity 52.8% at that threshold.
- Saved local model: `data/processed/m1/stage5/selected_model.joblib`; metadata: `selection.json`.

The artifact is fitted on development data only. Threshold-dependent development metrics are optimistic because cutoff selection reused OOF labels. Neither this artifact nor its probabilities are clinically validated or validated for Almaty. Final test evaluation, SHAP, endpoint validation and report integration remain Stage 6 work.

## Uncertainty, subgroup checks and release shift

The [executed notebook](03_m1_models.ipynb) contains 1,000 release/label-stratified paired bootstrap samples, conditional intervals, subgroup counts and sparse-group flags, release-specific weighted sensitivity metrics, and directional development release-shift results. All participants in these analyses are outside the reserved test set.

The directional release check trains/calibrates only on one development release and evaluates on the other. Recall differs appreciably by direction at the frozen pooled threshold (about 88.2% versus 68.6%). This is a robustness limitation, not an independent external test: model and threshold choice already used both development releases. It warns against assuming that the target recall transfers unchanged to a new population.

Intervals condition on the chosen predictions and recipe, omit tuning/selection uncertainty, and are not NHANES design-based intervals. Survey-weight sensitivity results are descriptive within each release, with no pooled national estimate.

## Simple implementation and reproducibility

Training is in [strong_models.py](../../src/glucoplan/screening/strong_models.py): explicit model settings, one nested-CV loop, one calibration experiment, then a frozen development fit. Two small compatibility helpers handle CatBoost cloning and release stratification inside calibration subsets. Supplementary tables and plots are produced in the notebook. No custom optimization framework was added.

CatBoost did not provide a Python 3.15 Windows wheel, so Stage 5 uses a separate Python 3.13 environment. The original `.venv` and fixed data partition are preserved. Exact package versions are recorded in [requirements-models.txt](../../src/glucoplan/screening/requirements-models.txt) and the local manifest.

With uv installed, setup from the repository root is:

```powershell
uv venv --python 3.13 .venv-models
uv pip install --python .venv-models/Scripts/python.exe -r src/glucoplan/screening/requirements-models.txt
```

For an existing environment, omit the first command. Train and test with:

```powershell
.\.venv-models\Scripts\python.exe src/glucoplan/screening/strong_models.py
.\.venv-models\Scripts\python.exe -m pytest -q
```

Then rerun all cells of `03_m1_models.ipynb` using `.venv-models` to regenerate supplementary analyses. Source data and assignments must be present from Stages 2-3; Stage 4 results are reused as the Logistic Regression reference. Generated participant data and model files remain ignored by Git.

## Validation evidence

- **59 tests passed** in the model environment, including estimator cloning/probability checks for all four requested families, category-safe SMOTENC, subset-relative calibration splits, and the simplicity rule.
- The notebook executed all code cells without errors, passed notebook-schema validation, and the two plots were visually inspected.
- OOF participant keys exactly match the 8,732 development keys and have no intersection with reserved test keys. Each participant retains one outer validation fold.
- The selected model was reloaded in a separate notebook kernel and produced valid probability outputs.
- Saved selection metadata binds the code, configuration and unchanged split. The local `manifest.json` records environment versions and output hashes.

The full official CDC comparison remains unresolved as documented in Stage 4. No additional input fields were introduced and no final-test performance has been reported.
