# M1 Stage 4 baseline report

Owner: Ospanov Dayan

Completed: 8 December 2026

Five fixed development folds, 8,732 participants, seed 42. No reserved test predictions or test performance were produced. No hyperparameters were searched. Logistic Regression uses L2 regularization, C=1 and max_iter=2000. Numeric standardization and categorical encoding are fitted separately within each training fold.

## Features actually used

| Model | Inputs used for predictions | Fitting |
|---|---|---|
| Dummy prior | No individual features | Positive fraction of the training fold |
| Logistic Regression | Age capped at 80, recorded sex, BMI, waist circumference | StandardScaler on age/BMI/waist; two one-hot sex indicators; regularized logistic model |
| Balanced Logistic Regression | Same four features | Same pipeline plus class_weight=balanced calculated within each training fold |
| Reduced CDC-inspired score | Age, recorded sex, BMI | Fixed points; no fitting; not the complete CDC questionnaire |

Height and weight contribute through BMI; they are not extra regressors. HbA1c supplies the binary outcome only. IDs, release, diagnosis, treatment, pregnancy, and survey weights do not enter either regression. DummyClassifier receives the feature frame through its API but ignores individual feature values. Both sex indicators are retained; interpret their coefficients jointly, not as independent causal effects.

The reduced score awards age points 0/1/2/3 at <40/40-49/50-59/60+, BMI points 0/1/2/3 at <25/25-<30/30-<40/40+, and one point for recorded male sex. It omits ethnicity-specific BMI adjustment. These partial points are not calibrated probabilities.

## CDC questionnaire feasibility and limitation

The [official CDC scoring explanation](https://www.cdc.gov/diabetes/widgets/risktest/how-your-test-is-scored.html) also requires family history, hypertension history, activity, and gestational-diabetes history. The reduced score omits all four. Missing answers were not asserted to be negative; this is an explicitly truncated score, not an imputed full questionnaire.

The [pre-pandemic MCQ codebook](https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2017/DataFiles/P_MCQ.htm) includes MCQ300c (close relative with diabetes). The [2021-2023 MCQ codebook](https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2021/DataFiles/MCQ_L.htm) states that MCQ300C was dropped. The [2021-2023 reproductive-health codebook](https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2021/DataFiles/RHQ_L.htm) has no gestational-diabetes history item. Current pregnancy status cannot substitute for gestational-diabetes history. Hypertension/activity are absent from the frozen profile table and have not been mapped into this reduced experiment.

Consequently, a full two-release official CDC benchmark is unavailable under this contract. The original RQ1 claim of beating the full CDC questionnaire remains unanswered. A separate, codebook-verified restricted-cohort study would be needed. All four implemented baselines use exactly the same development participants; no sample-availability advantage is introduced into their comparison.

## Development results

Thresholds below were selected from the same pooled out-of-fold predictions used to report threshold-dependent metrics. This reuse is optimistic and does not constitute independent threshold validation. AP and ROC-AUC do not depend on the selected cutoff. Recall >=0.80 is our research operating target, not a clinical recommendation.

| Model | AP | ROC-AUC | Cutoff | Recall | Precision | Specificity |
|---|---|---|---|---|---|---|
| dummy | 0.332 | 0.500 | 0.3321 | 100.0% | 33.2% | 0.0% |
| logistic | 0.517 | 0.722 | 0.2723 | 80.0% | 45.7% | 52.8% |
| logistic_balanced | 0.517 | 0.722 | 0.4268 | 80.0% | 45.7% | 52.7% |
| reduced_cdc_inspired | 0.489 | 0.709 | 3.0000 | 85.8% | 43.0% | 43.4% |

The dummy predicts every participant positive at its recall-target cutoff; its specificity is zero. At the default 0.5 cutoff it predicts everyone negative. Standard Logistic Regression at 0.5 has recall 32.2%, precision 55.6%, and specificity 87.2%; selecting a lower threshold increases recall while increasing false positives. Balanced Logistic Regression at 0.5 has recall 69.1%. This illustrates why comparisons need a defined operating rule.

Standard Logistic Regression's Brier score is 0.194, versus 0.214 for balanced Logistic Regression and 0.222 for the dummy. Smaller is better. The raw balanced model has similar ranking but worse probability accuracy in this experiment. No calibration procedure was fitted; reliability curves are diagnostic and sigmoid calibration remains a later experiment. Do not treat these probabilities as validated for Almaty.

The reduced score's selected cutoff is 3 points. An extra exploratory partial-score cutoff of 5 is recorded in the CSV, but it must not be interpreted as applying the full CDC's validated cutoff to an equivalent questionnaire. Its maximum is only 7 points.

## Saved outputs and uncertainty

[Executed baseline notebook](02_m1_baselines.ipynb) shows the features, metrics, fold variability, ranking chart, reliability plot, intervals, release-weight sensitivity, and regression coefficients.

`data/processed/m1/stage4/` contains OOF predictions, pooled metrics at selected and fixed cutoffs, fold metrics, coefficients, reliability-bin counts, subgroup results with sparse-group flags, release-specific weighted metrics, and conditional bootstrap intervals. Its manifest binds output hashes to the code, configuration, feature lists, split hash, thresholds, and bootstrap count. These participant-level files remain ignored by Git.

The 1,000 release/label-stratified bootstrap resamples reuse the same sampled participants across models. Intervals condition on the fitted predictions and chosen cutoffs; they exclude training/model-selection/threshold-selection uncertainty and are not survey-design confidence intervals. Weighted metrics are descriptive within each release; no pooled population inference is claimed. Fold metrics use cutoff 0.5 for probabilities (5 for the explicitly partial score); pooled selected-cutoff metrics are reported separately.

Coefficient means and standard deviations across folds are saved. Numeric coefficients refer to a training-fold standard deviation; BMI and waist are correlated, so their conditional coefficients need careful interpretation. Coefficients are not SHAP explanations, which remain Stage 6 work.

## Validation and reproduction

52 tests passed, including new threshold, tie-handling, score-boundary and probability-validation tests. The notebook executed without cell errors and passed schema validation. Source and split checks run before fitting. OOF participant keys were checked against development keys; no test key appears in predictions.

From the project root:

```powershell
.\.venv\Scripts\python.exe src/glucoplan/screening/baselines.py
.\.venv\Scripts\python.exe -m pytest -q
```

Running the script regenerates Stage 4 results and 1,000 bootstrap replicates. The notebook reads those outputs after checking hashes. No deployable final model is fitted or saved in this stage. Standard Logistic Regression is the reference for Stage 5; Random Forest and XGBoost still need comparison. The official CDC comparison limitation remains explicit.
