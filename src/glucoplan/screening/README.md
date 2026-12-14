# M1 NHANES baseline (W1-T6)

Owner: Ospanov Dayan. This PR implements the initial non-laboratory screening baseline, not the final extended model, API, Docker service, or weight forecast.

## Task and inputs

Predict the binary survey label `LBXGH >= 5.7` from **age capped at 80, NHANES-recorded sex, unrounded BMI, and waist circumference**. HbA1c is the label only. Height and weight derive BMI; they are not additional regressors. Diagnosis, medication, pregnancy, IDs and survey metadata are cohort/audit fields, never predictors.

This predicts current HbA1c-defined status, not future diabetes or meal response. It is a research screening task, not a confirmed clinical diagnosis or a validated Almaty service.

## Baselines and limitations

- Dummy training-fold prior: no individual inputs.
- Standard and balanced Logistic Regression: all four features; scaling and sex encoding fit inside each training fold.
- **Reduced CDC-inspired score:** age, sex and BMI points only. It omits family history, hypertension, activity, gestational history and ethnicity-specific BMI adjustment. It is not the official CDC questionnaire.

A full official score cannot be reproduced across both selected releases with the currently available fields. The 2021-2023 MCQ codebook drops family history (MCQ300C), and its RHQ file has no gestational-diabetes history item. Missing questionnaire items are not assumed to be negative. See [the baseline report](../../../notebooks/dayan/M1_STAGE4_REPORT.md) for official sources and the exact approximation. This PR does not answer the original RQ1 comparison against the full CDC tool.

## Data and preparation

The pinned source manifest [nhanes_sources.json](nhanes_sources.json) identifies eight public XPT files: DEMO, BMX, GHB and DIQ from combined 2017-March 2020 and August 2021-August 2023. Files are cached under ignored `data/raw/nhanes_m1/`. Do not append the constituent 2017-2018 sample to the combined release.

Join within release using SEQN with one-to-one validation. Retain examined adults 20+, exclude reported diabetes and insulin/diabetic-pill treatment under skip-aware rules, exclude positive pregnancy status and require confirmed nonpregnancy within the publicly reported female 20-44 group, and require complete valid core measurements/labels. Unknown required diagnosis/treatment answers are excluded; documented structural skips stay `not_asked`, not observed no. Known prediabetes/borderline responses can remain, but their answers are not predictors. Missing pregnancy status outside the reporting group is not proof of nonpregnancy. Medication ascertainment is not comprehensive.

The [data dictionary](DATA_DICTIONARY.md) defines fields/flags. Raw and derived participant-level data and model binaries are never committed. Download source URLs, checksums and schemas are tracked as metadata only. Original survey weights and design fields remain in audit tables; primary baseline fitting/evaluation is unweighted and makes no population-prevalence claim.

## Reproduce

Install the scoped dependencies in a virtual environment; notebook tools are optional:

```powershell
python -m pip install -r src/glucoplan/screening/requirements-m1.txt
python -m pip install -r src/glucoplan/screening/requirements-notebook.txt
python src/glucoplan/screening/prepare_data.py --download
python src/glucoplan/screening/stage3.py
python src/glucoplan/screening/baselines.py
```

Preparation yields 10,915 participants; the locked split reserves 2,183 and uses 8,732 for development with five fixed validation folds. Stage 4 never predicts or evaluates the reserved test set. Source hashes and CSV/assignment hashes are checked; changed snapshots fail rather than silently reassigning participants.

Generated tables live in ignored `data/processed/m1/` and its `stage3/` and `stage4/` folders. Features and targets are separate, row-aligned exports. The notebooks find the repository root and use the locked development loader. The two executed notebooks and the three stage reports preserve aggregate evidence only, not participant listings.

Run M1 tests (without network/data downloads):

```powershell
python -m pytest tests/test_m1_prepare_data.py tests/test_m1_stage3.py tests/test_m1_baselines.py -q
```

Existing food-budget/matching tests use the `src` import root. Run the combined suite from PowerShell with:

```powershell
$env:PYTHONPATH = (Join-Path (Get-Location) 'src')
python -m pytest -q
```

## Development results

| Baseline | Pooled OOF AP | ROC-AUC | Recall | Precision | Specificity |
|---|---|---|---|---|---|
| Dummy prior | 0.332 | 0.500 | 100.0% | 33.2% | 0.0% |
| Logistic Regression | 0.517 | 0.722 | 80.0% | 45.7% | 52.8% |
| Balanced Logistic Regression | 0.517 | 0.722 | 80.0% | 45.7% | 52.7% |
| Reduced CDC-inspired score | 0.489 | 0.709 | 85.8% | 43.0% | 43.4% |

Thresholds seek development recall >=0.80 while maximizing specificity; the score uses a development-selected cutoff, not an equivalent official CDC cutoff. Threshold-dependent values reuse OOF labels for cutoff selection and are optimistic. Bootstrap intervals condition on predictions and chosen thresholds. These are **development baseline results**, not final test results or clinical validation. Full metrics, coefficients, bin counts and uncertainty are in [02_m1_baselines.ipynb](../../../notebooks/dayan/02_m1_baselines.ipynb).

The [evaluation protocol](EVALUATION_PROTOCOL.md) documents metric definitions, calibration/uncertainty methodology, subgroup and weighting limitations. Later feature expansion, tuning and test evaluation are separate work.
