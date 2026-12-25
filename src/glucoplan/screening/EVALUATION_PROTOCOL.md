# M1 evaluation protocol

Version: `m1-evaluation-v1`, frozen 7 December 2026. Machine-readable settings: [evaluation_config.json](evaluation_config.json). This is a research protocol for contract `m1-profile-v1`; numerical operating targets below are project choices, not clinical standards.

## Reserved test set and development folds

The verified Stage 2 cohort is split 80% development and 20% test, with seed 42 and joint stratification by release and binary label. Keys are `(release, SEQN)`. Sorting by keys before splitting makes assignment independent of input row ordering. There is one record per participant; no participant appears in multiple partitions or folds.

`data/processed/m1/stage3/split_assignments.csv` records participant keys, partition, and one of five development validation folds. Test participants have fold `-1`. The split manifest binds assignments to the configuration, sklearn version, and Stage 2 output hashes. Reruns verify this lock rather than silently replacing it. Keep the assignment file with the ignored local dataset and preserve its checksum in the Stage 3 report.

Stratification uses test labels only to construct the split. Stage 2 integrity checks and summaries already inspected the full cohort, so this is a reserved final evaluation set, not a claim that nobody has ever seen its aggregate labels. No model selection, threshold selection, calibration, feature decisions, or new EDA may use it. The Stage 3 loader filters out test keys before returning development EDA data. These are workflow controls, not an access-security boundary.

Do not recreate the test set to improve results. Open final test predictions only after freezing model family, features, preprocessing, hyperparameters, calibration, and threshold. Evaluate the prespecified models together once for the report. Subsequent changes require a declared exploratory analysis or a new independent test source.

Participant independence does not guarantee household or survey-cluster independence. The primary split is by participant; we do not claim validation in wholly unseen PSUs or geography.

## Development and model selection

Use the five persisted folds for baseline comparisons. A fixed model generates out-of-fold predictions by fitting on four folds and predicting the fifth. Every participant must receive one prediction from a model that did not train on them.

For tuned models, use three-fold stratified inner CV inside each outer training fold. Inner CV also stratifies by release and label. Outer validation labels cannot influence inner hyperparameters, preprocessing, resampling, or calibration. Generate nested out-of-fold predictions for model comparison and threshold selection. For the final chosen family, repeat the predefined inner search on all development data, fit the frozen procedure on all development data, and evaluate on the reserved test set. Development model selection can be optimistic; final test evaluation is the independent performance estimate.

Rank models by mean outer-fold **average precision** (higher is better). If models are within 0.01 average precision, prefer Logistic Regression over Random Forest over XGBoost to limit unnecessary complexity. Report the individual fold results and pooled out-of-fold metrics, not just the best fold. The CDC questionnaire retains its official scoring and threshold; an approximate implementation must be labeled and assessed on the same eligible comparison subset.

The 0.01 preference margin is a pragmatic prespecified rule, not a statistical equivalence test.

Stage 5 amendment, 8 December 2026, specified before fitting the new families: compare Random Forest, XGBoost, LightGBM and CatBoost with three fixed candidate settings each, using the existing five outer/three inner folds. Extend the simplicity preference order to Logistic Regression, Random Forest, XGBoost, LightGBM, CatBoost, then SMOTENC Logistic Regression. The SMOTENC baseline is a fixed-C imbalance sensitivity experiment, not another tuned family. Keep the four existing features; no questionnaire or diet extension is included in this run.

For tree models, recorded sex has exactly two integer categories. Random Forest, XGBoost and LightGBM split this binary code directly (equivalent partitions to one-hot encoding with two levels); CatBoost receives it explicitly as a categorical feature. No scaling, imputation or learned feature transformation is required for these four tree inputs. Logistic Regression retains fold-local scaling and one-hot encoding. Each search includes a class-weight setting; XGBoost's positive-class multiplier is fixed at 2 rather than estimated from validation labels.

After family selection, compare its nested raw OOF probabilities with sigmoid calibration, fitted only inside outer training data. Tuning, when required, is repeated within calibration-training subsets with release/label stratification. Adopt sigmoid calibration only when OOF Brier score improves and pooled OOF average precision decreases by no more than 0.01. This development-based calibration choice is itself selection; the final reserved test set remains necessary for independent evaluation. Freeze the chosen recipe and fit it on development data in Stage 5; final test evaluation is deferred to Stage 6.

## Preprocessing and measurement handling

The feature allowlist remains age, source-coded sex, BMI, and waist. Use `make_preprocessor()` from [stage3.py](stage3.py) inside an sklearn `Pipeline`: scale numeric fields for Logistic Regression and one-hot encode sex; trees can use the unscaled numeric variant. Do not fit preprocessing before CV. See [sklearn leakage guidance](https://scikit-learn.org/stable/common_pitfalls.html).

V1 is complete-case: no imputation is performed. A missing required inference input is rejected. No new field is admitted solely because its development correlation looks promising. Extensions require an updated contract and evaluation record.

Retain source-verified finite positive measurements, including extreme BMI values. Do not trim using full-cohort percentiles or outcomes. At inference, apply the contract's physical/unit/category validation. A nonblocking `outside_training_range` warning may compare continuous inputs with the fitted training minimum and maximum; compute these bounds within each training fold during evaluation and on all development data for deployment. Age is capped at 80, and sex follows explicit source categories. An out-of-range warning is not proof of invalid data and does not establish model reliability within the bounds.

SMOTE, if evaluated, belongs only within inner/outer training folds and must respect categorical features. Never resample validation, calibration-validation, or test participants. Compare class weights separately. Class weighting and oversampling can affect calibration; assess it explicitly.

## Metrics and decision threshold

Report recall/sensitivity, precision, specificity, F1, ROC-AUC, and a confusion matrix with rows = true class and columns = predicted class, ordered `[0, 1]`.

Use **average precision**, `sklearn.metrics.average_precision_score`, as the primary precision-recall summary; label it `AP` or `PR-AUC (average precision)`. It is not trapezoidal integration of a precision-recall curve. Include the positive fraction as its reference baseline. [Metric definition](https://scikit-learn.org/stable/modules/generated/sklearn.metrics.average_precision_score.html)

For each learned model, select a threshold using its pooled development out-of-fold probabilities only: among observed probability cutoffs that achieve recall at least **0.80**, choose maximum specificity; break ties by the highest threshold. Predict positive when probability is greater than or equal to the threshold. Retain a prespecified 0.5-threshold comparison as secondary. Report precision and the positive-screen rate alongside recall; the 0.80 target does not guarantee clinical usefulness. Never adjust the threshold using final test results.

For calibration, report Brier score, log loss, and a reliability curve with 10 fixed-width probability bins (omit empty bins but show counts). Compare uncalibrated probabilities with sigmoid calibration where needed. Fit calibration only inside the outer training data with three-fold inner cross-validation; outer-fold predictions remain out of sample. Do not fit a calibrator to the pooled outer predictions and then call its in-sample output out of fold.

Define metrics with zero predicted positives as precision/F1 zero and disclose the case. ROC-AUC is undefined in a one-class subset; report missing rather than inventing a value. Reject non-finite or out-of-[0,1] probabilities.

## Survey weighting

Primary training, tuning, threshold selection, and performance estimates are **unweighted**, describing the selected research cohort. This is not a nationally representative prevalence or clinical performance claim. Do not concatenate original weights into a pooled population estimator.

As a sensitivity analysis, report release-specific weighted metrics using each participant's original `WTMECPRP` or `WTPH2YR` on that release's out-of-fold predictions, then on its final test subset. These are descriptive weighted metrics for the restricted complete-case cohort, not proof that selection bias has been corrected. Do not average them into a claimed pooled US estimate. No population-weighted model fitting is planned for v1; class weights are a separate imbalance experiment.

NHANES weights account for sample design and nonresponse, and the 2021-2023 HbA1c documentation specifically recommends phlebotomy weights for blood-analyte analyses. Survey-design inference additionally requires stratum and PSU handling. Sources: [NHANES weighting tutorial](https://wwwn.cdc.gov/nchs/nhanes/tutorials/weighting.aspx), [GHB_L analytic notes](https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2021/DataFiles/GHB_L.htm).

## Uncertainty, subgroups, and release robustness

Report 95% percentile intervals from 1,000 bootstrap resamples of frozen predictions, seed 42, stratified by release and label. Compare models using paired resamples of the same participants. These intervals condition on the selected model and observed cohort composition; they do not incorporate tuning uncertainty or the full NHANES survey design. Weighted sensitivity metrics remain descriptive; do not present participant-bootstrap intervals as design-based survey intervals.

Prespecified subgroup summaries: release, source-coded sex, age groups 20-39/40-59/60+, and BMI bands below 25/25 to below 30/30+. Report denominators and class counts. If a group has fewer than 100 participants or fewer than 20 positives or negatives, mark estimates as sparse; avoid subgroup performance rankings. Do not tune subgroup-specific thresholds on these results.

Use development participants only for directional release-shift checks: train the fixed selected procedure on pre-pandemic development participants and evaluate on 2021-2023 development participants, then reverse direction. Any tuning/calibration uses only the training release. Keep the pooled validation-selected threshold fixed and label this an exploratory development robustness check: that threshold and model choice have already seen both development releases. It is not an independent external test.

Stage 3 EDA examines missingness and eligibility-selection effects among non-test adults, source-verified measurement extremes, predictor distributions, correlations, and release differences. Excluded adults can differ because of known diabetes and other contract rules, not only because of missingness. Do not attribute all selection differences to complete-case processing.

## Approved survey and diet extension

The user approved extending beyond the compact inputs on 8 December 2026. [EXTENDED_CONTRACT.md](EXTENDED_CONTRACT.md) defines a separate comparison with 4, 7 and 13 raw features, keeping the original cohort and participant folds. Missing new fields are imputed/encoded only inside inner and outer training folds; this does not change the original complete-case profile contract or its saved results.

The extension retunes every model/feature-set pair under the same three-candidate budget, reports mean fold AP and paired conditional uncertainty for feature increments, and checks release and observed-diet subsets. It preserves the previous artifact and defers any new calibration, final artifact promotion and one-time final test evaluation. Dietary collection-mode/timing differences, practical input collection and nonresponse require explicit interpretation. Existing full-cohort survey weights are not repurposed to claim population-representative performance of imputed diet models.
