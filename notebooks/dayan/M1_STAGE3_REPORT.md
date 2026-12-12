# M1 Stage 3 completion report

Owner: Ospanov Dayan

Completed: 7 December 2026

Protocol: `m1-evaluation-v1`; contract: `m1-profile-v1`.

Stage 3 reserved the final test participants, fixed five development folds, executed development-only EDA, and specified preprocessing and evaluation rules. No predictive model, calibrator, or operating threshold has been fitted or selected.

## Reserved partitions

| Partition | Participants | Use |
|---|---|---|
| Development | 8,732 | EDA, model development, validation, calibration and threshold selection |
| Reserved test | 2,183 | Final evaluation after all model choices are frozen |

Assignments use seed 42, a 20% test fraction, and release-plus-label stratification. Participant keys are unique across partitions; every development participant belongs to exactly one validation fold and every test participant has fold -1. Split construction necessarily reads labels for stratification. Full-cohort integrity summaries were already viewed during Stage 2; no claim is made that the reserved labels have never been seen in aggregate.

The exact assignment file is ignored with the dataset. Its SHA-256 is:

```text
a74a2098f5a82c1d703ab87eed698b9ba9a5f9ed737201a8842a4ec68dfff5c3
```

The split manifest binds this file to the Stage 2 CSV hashes, the configuration, and sklearn 1.9.1. Offline reruns verified identical assignments. A changed input, configuration, or saved assignment causes failure rather than silent reassignment.

## Development findings

| Release | Participants | Positive labels | Positive fraction |
|---|---|---|---|
| 2017_march_2020 | 5053 | 1775 | 35.13% |
| 2021_2023 | 3679 | 1126 | 30.61% |

There are 2,901 positive and 5,831 negative development labels, an overall positive fraction of 33.22%. All counts and fractions are unweighted cohort descriptions.

- All four required predictors are complete and finite by the complete-case contract. Missingness in the excluded population remains a selection concern.
- Development BMI spans 11.12-82.04 kg/m^2. Source/published BMI consistency checks find no mismatches. Retain verified extremes; no outlier threshold or exclusion was introduced.
- BMI and waist have Spearman correlation 0.901. Retain both contracted predictors for baseline comparison; this correlation alone is not a feature-selection result.
- Non-test excluded adults are older on average than included development adults in each release. Exclusions include known diabetes, treatment, pregnancy ascertainment and missingness; this is not solely an effect of missing measurements.
- The two releases differ in age distributions and label fractions. The protocol therefore includes release-specific results and an exploratory development-only directional release-shift check.

The [executed EDA notebook](01_m1_eda.ipynb) includes aggregate tables, development label fractions, predictor distributions, a correlation heatmap, and missingness plots. Histogram bins are shared across releases. Test keys are removed before the notebook's EDA audit population is created. It contains no participant listings.

## Frozen evaluation choices

- Unweighted primary fitting and evaluation; descriptive weighted sensitivity metrics within each release using its own weight column. No pooled population claim.
- Five persisted outer folds for model comparison; three-fold inner CV for tuning/calibration within outer training data.
- Average precision is the primary precision-recall metric. Report recall, precision, specificity, F1, ROC-AUC, confusion matrices, and calibration alongside it.
- Learned-model thresholds come from pooled out-of-fold development probabilities: achieve recall at least 0.80, maximize specificity, then prefer the highest threshold. This is a research operating target, not a clinical standard.
- Fit scaling and categorical encoding inside each training fold. No imputation or automatic trimming in v1.
- Assess Brier score, log loss and fixed-bin reliability curves. Calibration must not use outer-validation or final-test labels for fitting.
- Prespecify release, sex, age and BMI subgroup summaries, sparse-group cautions, and 1,000 paired bootstrap resamples for conditional uncertainty intervals.

Full definitions, model selection rules, limitations, and official references are in [EVALUATION_PROTOCOL.md](../../src/glucoplan/screening/EVALUATION_PROTOCOL.md).

## Reproduce

From the repository root:

```powershell
.\.venv\Scripts\python.exe src/glucoplan/screening/stage3.py
```

This verifies the source snapshot and saved partitions, then regenerates development aggregate CSV summaries. The five development summary CSVs, plots, assignments, and split manifest live under `data/processed/m1/stage3/` and remain ignored by Git.

For notebook execution, optional pinned tools are listed in `src/glucoplan/screening/requirements-notebook.txt`. Run the notebook using the project virtual environment. Its setup finds the repository root and uses the same locked loader.

## Validation evidence

- **44 tests passed**, including eight new checks for participant/fold isolation, deterministic row-order-independent splits, frozen-file tampering, changed source snapshots, exclusion of test keys from EDA, training-only scaling, and invalid categorical inputs.
- All notebook code cells executed without cell errors; its notebook schema was validated.
- Four plots were visually reviewed for labels, legibility and clipping.
- Existing Stage 2 outputs were verified, not regenerated or modified.

## Stage 4 handoff

Implement the CDC questionnaire mapping and Logistic Regression baseline using the fixed development folds. Verify availability of CDC questionnaire items before claiming an exact reproduction; source approximation must be disclosed. Use the common eligible comparison subset when necessary. Do not open reserved test predictions during baseline development.
