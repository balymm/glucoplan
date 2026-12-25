# M1 final research model card

Version: `m1-final-v1`, 8 December 2026. Owner: Ospanov Dayan.

## Intended task and scope

Estimate the probability of **current measured HbA1c >=5.7%** in adults aged 20+ under the NHANES-derived screening cohort rules. The target combines HbA1c in the prediabetes and diabetes ranges. It is not a confirmed diagnosis, diabetes-type classifier, future disease forecast, or meal-response model. The prototype cannot rule out disease and does not recommend medication or insulin doses.

Use for project research and demonstration only. Performance is moderate overall and uneven by age; it is not validated for clinical deployment or for Almaty users. The full official CDC questionnaire comparison remains unavailable across the selected releases, so no claim of superiority over the official score is supported.

## Training data and inputs

Public NHANES 2017-March 2020 and August 2021-August 2023, merged by participant within release. Final cohort: 10,915 participants. Development: 8,732; reserved test: 2,183. Participant partitions are fixed and stratified by release/label. Known diabetes and reported insulin/diabetic-pill use are excluded under questionnaire routing rules; known prediabetes is allowed. Medication ascertainment is not comprehensive. Pregnancy reporting is limited in the public source, as documented in the original contract.

Extended inputs: age capped at 80, NHANES-recorded sex, BMI, waist circumference, hypertension history, cigarette status, sitting minutes/day, and day-one energy/carbohydrate/protein/fat/fibre/total-sugar intake. Compact inputs: the first four only. The API accepts height and weight to derive BMI. Eligibility fields do not enter the predictor matrix.

Original core inputs must be complete. New numeric fields use saved training medians and missing indicators; categorical missingness uses an explicit unknown value before one-hot encoding. Numeric scaling and all imputation/encoding are fitted within training partitions. Dietary zeros are valid for reliable recalls. The API accepts either all six reliable previous-day nutrient totals or none; it does not equate planned-meal nutrients to previous-day intake.

Day-one recall is a noisy single day rather than usual intake. Its collection changed from in-person to telephone 3-7 days after examination, limiting cross-release comparability and immediate screening claims. Prior advice to people with known prediabetes may also affect diet. Missing diet is more frequent in the newer release. No causal dietary effect is claimed.

## Frozen models and selection

The user explicitly authorized finalizing thirteen-feature Logistic Regression, overriding the extension's provisional fewer-input recommendation. Compact Logistic Regression is the prespecified practical comparison. Each is a three-component sigmoid-calibrated ensemble of standardized, regularized Logistic Regression pipelines. C is chosen from 0.1/1/10 in three-fold release/label-stratified inner searches; calibration is fitted without its calibration-validation participants. Five outer-fold development predictions compare raw and sigmoid options.

The saved rule selected sigmoid for a small Brier improvement with AP preserved. The improvement is tiny and does not establish practical calibration superiority. All model fitting, calibration choices, thresholds and range metadata were fixed before final-test access. No fitting used test outcomes.

Frozen thresholds: **0.27535274263910625 extended**, **0.273330825101543 compact**. They seek development recall >=0.80 while maximizing specificity; that is a project choice, not a clinical screening standard. Test results do not trigger retuning.

`data/processed/m1/final/freeze.json` binds each model's checksum, feature order, calibration, ranges, development snapshot, source snapshot and split. It is an immutable pre-test snapshot. The separate `test_opened.json` ledger records completed test access and the cached prediction hash. Final artifacts contain only sklearn prediction pipelines; experiment search objects are discarded after fitting.

## Reserved test results

725 positive and 1,458 negative labels; 2,183 total. Metrics are unweighted cohort estimates, not population estimates.

| Metric | Extended | Compact |
|---|---|---|
| AP | 0.5460 | 0.5156 |
| ROC-AUC | 0.7429 | 0.7269 |
| Recall at frozen cutoff | 81.24% | 81.93% |
| Precision at frozen cutoff | 47.50% | 46.52% |
| Specificity at frozen cutoff | 55.35% | 53.16% |
| Brier score | 0.1878 | 0.1928 |

Extended confusion counts: TP 589, FN 136, TN 807, FP 651. More than half of positive screens are false positives. A negative screen does not exclude elevated HbA1c. At the prespecified 0.5 cutoff, extended recall is 37.5% and precision 56.4%; that operating point was not selected for use.

Conditional 95% bootstrap intervals for the extended model: AP 0.514-0.582; ROC-AUC 0.720-0.763; recall 78.1-84.0%; precision 45.6-49.2%; specificity 52.5-57.8%. The paired AP difference versus compact is approximately +0.0304, with conditional interval +0.0169 to +0.0454. These 1,000 paired release/label-stratified participant resamples condition on the frozen recipes and observed class composition. They omit selection/tuning and NHANES survey-design uncertainty. The recall interval includes values below the 80% development target.

## Important subgroup limitations

| Test age group | Participants | Positive labels | Recall | Specificity |
|---|---|---|---|---|
| 20-39 | 682 | 96 | 26.0% | 89.1% |
| 40-59 | 700 | 263 | 78.7% | 57.0% |
| 60+ | 801 | 366 | 97.5% | 8.3% |

The model misses most positive cases in younger adults and screens most older adults positive. Aggregate recall must not be represented as uniform across ages. This limitation was already visible in development data. No age-specific cutoffs were tuned after subgroup inspection or after test access.

Release-level test precision also differs: approximately 52.3% in the earlier release and 41.8% in the newer one. Small cohort/domain differences can affect performance and cutoff behavior. No unseen-household/PSU/geographic split or independent Kazakhstan cohort was tested. HbA1c interference, self-reported input error and complete-case selection add further limitations.

## Explanations

Permutation SHAP explains the final extended model's probability function on 40 sampled development profiles using 20 development background profiles, seed-controlled, with three permutation cycles. Local probability additivity was verified numerically. Local values and global mean absolute values are saved under the ignored final data folder.

Calories, carbohydrate, age and fat have the largest average absolute attributions in this small sample. Calories and macronutrients are strongly related, and independent masking can create unrealistic combinations; attribution ranks may therefore be unstable. SHAP is not causal evidence and must not be converted into individual dietary or treatment advice. These are sampled explanations, not an exhaustive clinical review.

## API behavior and reproducibility

See [API instructions](../api/README.md), the [final notebook](../../../notebooks/dayan/05_m1_final.ipynb), and [completion report](../../../notebooks/dayan/M1_FINAL_REPORT.md). The local API verifies model checksums, rejects invalid/ineligible inputs, discloses imputed/range inputs, identifies its variant and returns explicit research-use limitations. Auto mode uses compact when no additional inputs are supplied, otherwise extended. No request-time learning or request-body persistence is implemented.

Artifacts remain local/ignored. Do not load untrusted joblib files. Do not refit on all participants and describe that new artifact as the one evaluated here. The CLI verifies an existing freeze rather than refitting; later evaluation calls use cached test predictions and reject a changed freeze. Future improvements need a new version and an independent evaluation strategy because this reserved test set is now consumed.

Docker image build and local startup are verified. Live HTTP checks passed for health/docs/schema, compact and extended predictions, and invalid/ineligible input rejection. Container inference matches local probabilities to 1e-12, with localhost-only port 8000 and a read-only model mount. FastAPI integration tests, serialization/inference parity and portable loading without boosting/SHAP libraries were also validated locally. Shared API files still require teammate review before merging under the repository workflow.
