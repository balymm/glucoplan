# M1 screening implementation plan

Owner: Ospanov Dayan

Branch: `ospanov/m1-screening`

Created: 7 December 2026

M1 estimates whether an adult's current HbA1c is in the prediabetes-or-diabetes range from non-laboratory inputs. It does not predict a meal's glucose response (M3), future diabetes onset, or a clinical diagnosis.

This is the working plan for all six stages. Check off tasks only when their deliverables exist. Finalize each stage by filling in its completion record with evidence and decisions. Proposed choices below can change before implementation; record the reason for any change.

## Progress

| Stage | Status | Completion evidence |
|---|---|---|
| 1. Define the prediction contract | Complete as specification | Verified contract in `src/glucoplan/screening/README.md`, 7 December 2026 |
| 2. Build the NHANES dataset | Complete | Pipeline, pinned sources, data dictionary, and `M1_STAGE2_REPORT.md`; 10,915 included participants |
| 3. Explore data and establish evaluation | Complete | Executed `01_m1_eda.ipynb`, locked split, evaluation protocol, and `M1_STAGE3_REPORT.md` |
| 4. Implement baselines | Complete with CDC substitution documented | Dummy, two Logistic Regression variants, reduced CDC-inspired score; full official CDC comparison remains unanswered |
| 5. Train and compare stronger models | Complete including survey/diet comparison | Compact experiment preserved; 4/7/13-feature study in `M1_EXTENDED_FEATURES_REPORT.md` |
| 6. Explain and package the result | Local research implementation complete | Frozen candidates, once-only test results, SHAP, validated `/risk`, `M1_FINAL_REPORT.md`; Docker build and live HTTP checks verified |

## Stage 1. Define the prediction contract

### Finalized contract

The authoritative specification is [the screening module contract](../../src/glucoplan/screening/README.md), version `m1-profile-v1`, checked against both planned NHANES releases on 7 December 2026. The summary below follows that contract. Implementation and data-level verification begin in Stage 2.

**Target:** `elevated_hba1c = 1` when measured HbA1c is at least 5.7%; otherwise `0`. Missing HbA1c is not a negative label: exclude it from supervised training. NHANES stores HbA1c percentage in `LBXGH`.

The official CDC ranges are below 5.7% (normal), 5.7-6.4% (prediabetes), and at least 6.5% (diabetes). Combining the latter two into one positive class is our modeling choice. HbA1c percentage is a laboratory measurement, not a probability of disease. Sources: [CDC A1C guidance](https://www.cdc.gov/diabetes/diabetes-testing/prediabetes-a1c-test.html), [NHANES GHB_L codebook](https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2021/DataFiles/GHB_L.htm).

**Population:** examined adults aged 20 or older, excluding reported diabetes, reported insulin/diabetic-pill use, and unresolved eligible questionnaire answers under the contract's skip-aware rules. Known prediabetes and borderline responses are allowed. Require confirmed nonpregnancy for recorded females aged 20-44; retain structurally missing pregnancy status outside that reporting group with the documented limitation. The questionnaire does not establish absence of every glucose-lowering medicine. See the module contract for exact inclusion codes and inference eligibility checks.

**Initial inputs:** age, dataset-recorded sex, height in cm, weight in kg, and waist circumference in cm. Require complete inputs, cap model age at 80, and derive unrounded BMI identically in training and inference. The ordered predictor allowlist is `age_topcoded`, `sex_nhanes`, `bmi`, `waist_cm`. NHANES uses examination measurements; user-entered measurements may introduce additional error. Stage 3 will define additional distribution-based support checks. Sources: [DEMO_L](https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2021/DataFiles/DEMO_L.htm), [BMX_L](https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2021/DataFiles/BMX_L.htm).

**Candidate extensions:** physical activity, family history, hypertension history, and dietary variables. Verify cross-cycle availability and match the inference questions to the training definitions. Keep a simple profile-only baseline and assess whether adding diet improves it.

**Excluded predictors:** HbA1c, glucose labs, insulin labs, diagnosis answers, diabetes medication use, diagnosis follow-up fields, participant IDs, survey weights, and administrative metadata. Keep cohort-selection fields separately. Source for diagnosis and medication fields: [DIQ_L](https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2021/DataFiles/DIQ_L.htm).

**Output:** `probability_elevated_hba1c`, `screen_positive`, `threshold`, `model_version`, and `contract_version`. Check calibration before release. Select the decision threshold using validation data; do not invent low/medium/high categories.

### Tasks and completion criteria

- [x] Freeze the population, exclusions, and handling of unknown answers.
- [x] Freeze the target rule and specify original HbA1c retention for label auditing only.
- [x] Define required inputs, units, allowed values, missing-input behavior, and feature derivations.
- [x] Create an explicit predictor allowlist and leakage exclusion list.
- [x] Specify output semantics and the intended use of a positive screening result.

**Deliverable:** a finalized contract in `src/glucoplan/screening/README.md`, including a feature dictionary and example request/response. This stage is complete when data preparation and inference can follow the same unambiguous specification.

**Completion record:** Date: 7 December 2026. Evidence: `src/glucoplan/screening/README.md`, contract `m1-profile-v1`, with eight official NHANES codebook links and CDC label guidance. Decisions: complete-case initial model; age top-coded at 80; explicit handling of limited pregnancy reporting and medication skips; known prediabetes retained; exclusions describe reported insulin/pills rather than claiming comprehensive treatment ascertainment. Specification finalized; no data processing, model training, or endpoint implementation is claimed.

## Stage 2. Build the NHANES dataset

- [x] Select and record the exact NHANES releases, download URLs, file versions, and variables. Use the combined 2017-March 2020 release and August 2021-August 2023; preserve release identity and defer pooled weighting to Stage 3.
- [x] Download demographics, body measurements, HbA1c, and diagnosis/medication questionnaires for both releases. No extended features are approved for v1.
- [x] Join using participant ID within each release; check uniqueness and unexpected row multiplication.
- [x] Normalize feature names and units; handle categorical codes, refusal/don't-know responses, and structural missingness per variable while preserving source values in the audit table.
- [x] Apply the Stage 1 cohort rules and create labels without exposing target-related fields to predictors.
- [x] Save a cohort flow table showing rows removed by each exclusion, class counts, a data dictionary, and source provenance.
- [x] Preserve relevant survey-design fields separately, including `WTMECPRP` and `WTPH2YR`. Pooled weights and weighted evaluation remain Stage 3 decisions.

**Deliverables:** `src/glucoplan/screening/prepare_data.py`, `DATA_DICTIONARY.md` and `nhanes_sources.json` in the module folder, generated tables under `data/processed/m1/`, and [M1_STAGE2_REPORT.md](M1_STAGE2_REPORT.md). Raw and processed data stay uncommitted, as required by the repository.

**Done when:** one documented command reproduces the table; IDs are unique; labels, cohort counts, missing codes, and predictor exclusions pass meaningful checks.

**Completion record:** Date: 7 December 2026. Evidence: all eight official files downloaded and pinned by SHA-256; 10,915 participants included (6,317 pre-pandemic and 4,598 in 2021-2023), including 3,626 positive labels; 36 tests passed; independent real-output checks passed; an offline rerun reproduced all six CSV hashes. No contract deviations. Source values and structural skips remain auditable; counts are unweighted. No model or test split has been created.

## Stage 3. Explore data and establish evaluation

- [x] Create and execute `notebooks/dayan/01_m1_eda.ipynb` after preparing the dataset.
- [x] Reserve a test set before feature selection or model tuning; persist release/label-stratified assignments, seed 42, and input hashes.
- [x] Keep each participant in one partition and one of five development folds; one record per person remains.
- [x] Inspect class balance, missingness, source-verified extremes, and distributions on development data; exclude test keys before EDA.
- [x] Define preprocessing fitted inside training folds: complete-case v1, categorical sex encoding, scaling for Logistic Regression, no imputation.
- [x] Define recall, precision, specificity, F1, average precision, ROC-AUC, confusion matrices, Brier score, log loss, and reliability curves.
- [x] Predefine threshold selection, subgroups, unweighted primary analysis, and release-specific survey-weight sensitivity checks.
- [x] Define conditional bootstrap uncertainty and exploratory development-only directional release-shift checks.

**Deliverables:** [executed EDA notebook](01_m1_eda.ipynb), `src/glucoplan/screening/evaluation_config.json`, `stage3.py`, `EVALUATION_PROTOCOL.md`, and [M1_STAGE3_REPORT.md](M1_STAGE3_REPORT.md). Participant assignments and their lock manifest remain under ignored `data/processed/m1/stage3/`.

**Done when:** all models can use the same development protocol and untouched test set, with preprocessing leakage prevented.

**Completion record:** Date: 7 December 2026. Evidence: 8,732 development and 2,183 reserved test participants; five development validation folds; executed and schema-validated notebook; four visually reviewed plots; 44 tests passed; repeated split verification leaves assignments unchanged. Stage 2 aggregate integrity summaries were already viewed; no test model performance or new test EDA was used. No model trained. Full evaluation definitions and limitations are in the module protocol.

## Stage 4. Implement baselines

- [ ] Reproduce the full official CDC questionnaire: unavailable across both selected releases; family history was dropped in 2021-2023 and the reproductive-health file lacks gestational-diabetes history. Full RQ1 comparison remains unanswered.
- [x] Verify questionnaire feasibility; document omitted items and label the age/sex/BMI approximation as a reduced CDC-inspired score.
- [x] Evaluate all implemented baselines on the same 8,732 development participants.
- [x] Train standard and balanced Logistic Regression with fold-local preprocessing; include a dummy-prior reference.
- [x] Select thresholds using the Stage 3 out-of-fold validation rule; disclose threshold-selection optimism.
- [x] Save fold and pooled metrics, fixed-cutoff comparisons, probability diagnostics, coefficients, subgroups, weighted sensitivity, and 1,000-replicate conditional intervals.

**Deliverables:** `src/glucoplan/screening/baselines.py`, [executed baseline notebook](02_m1_baselines.ipynb), and [Stage 4 report](M1_STAGE4_REPORT.md) showing the exact features used. Ignored outputs and provenance are in `data/processed/m1/stage4/`.

**Done when:** the baseline comparison is reproducible and any questionnaire approximation is explicit. This is the first working M1 milestone.

**Completion record:** Date: 8 December 2026. Standard Logistic Regression achieved development AP 0.517 and ROC-AUC 0.722. Both variants use age, recorded sex, BMI and waist. Reduced score uses age/sex/BMI only. 52 tests passed; notebook executed. No reserved test predictions. Deviation: full CDC reproduction is replaced by an explicitly reduced score because required questionnaire items are unavailable across releases; no superiority claim against the official CDC questionnaire is supported.

## Stage 5. Train and compare stronger models

- [x] Train Random Forest, XGBoost, LightGBM and CatBoost with five fixed outer folds and three inner folds.
- [x] Compare class weighting with category-aware SMOTENC; resample training folds only.
- [x] Tune on development data with three prespecified settings per tree family; save per-fold choices.
- [x] Preserve the original four-feature experiment as a reference.
- [x] Complete the approved survey/diet extension: compare 4, 7 and 13 raw inputs on the same development participants and folds, with training-only imputation; save paired uncertainty and observed-diet/release checks.
- [x] Assess raw probabilities and nested sigmoid calibration without final test labels.
- [x] Select model and threshold using the saved simplicity/calibration rules; record mean-fold and pooled metrics separately.
- [x] Final held-out evaluation completed in Stage 6 after freezing both recipes; no test-guided tuning.

**Deliverables:** `src/glucoplan/screening/strong_models.py`, pinned `requirements-models.txt`, [executed model notebook](03_m1_models.ipynb), and [Stage 5 report](M1_STAGE5_REPORT.md). Nested OOF metrics, settings, intervals, subgroups, robustness checks, and the selected development-fit model are under ignored `data/processed/m1/stage5/`.

**Done when:** the selected model has a documented comparison against both baselines, and results can be reproduced. Improvement is an empirical result, not a requirement to claim success.

**Completion record:** Date: 8 December 2026. CatBoost leads mean fold AP (0.5289 versus Logistic Regression 0.5199), but the 0.0091 gap falls within the predefined 0.01 simplicity margin. Logistic Regression is retained with a very small sigmoid calibration improvement and cutoff 0.27267156. All models use age, sex, BMI and waist. 59 tests passed; notebook executed; 1,000 bootstrap samples and release-shift checks saved. Python 3.13 model environment added because CatBoost lacks a Python 3.15 wheel. No test evaluation or additional input features. Full CDC limitation from Stage 4 remains.

**Extension completion:** 8 December 2026. [Executed extension notebook](04_m1_extended_features.ipynb) and [extension report](M1_EXTENDED_FEATURES_REPORT.md) compare all five families on 4, 7 and 13 raw inputs. Logistic Regression mean fold AP improves 0.5199 to 0.5298 to 0.5422. The fewer-inputs-within-0.01 rule provisionally recommends seven-feature Random Forest (0.5395); no new artifact is promoted. All 8,732 development participants and original folds are retained; new missing fields are handled inside training folds. 72 tests pass. The previous compact artifact is preserved but provisional for the broader M1 study. Stage 6 must resolve final feature availability, calibration and recipe before final test evaluation; the full CDC comparison remains unavailable.

## Stage 6. Explain and package the result

- [x] Produce global and 40 sampled local probability SHAP explanations with numerical additivity checks and noncausal interpretation.
- [x] Review development errors before test access; report prespecified final-test subgroups and release differences without tuning cutoffs.
- [x] Save portable preprocessing/calibration/model pipelines, feature order, frozen thresholds, dependency pins, hashes and access ledger.
- [x] Implement reusable prediction and shared `/risk` entrypoint; teammate review remains required before merging.
- [x] Validate units, strict types/categories, complete core inputs, eligibility, reliable all-or-none diet fields and invalid inputs.
- [x] Complete meaningful tests, including prediction parity, serialization, corrupt artifacts and cached-test/changed-freeze guards.
- [x] Document population, measurement, label, collection-mode/timing and age-group performance limitations in the model card.
- [x] Provide a synthetic API demo, fully executed final notebook, results and run/Docker instructions. Docker image build/startup and live HTTP requests are verified; model mount is read-only.

**Deliverables:** inference code in `src/glucoplan/screening/`, shared API integration, model metadata, explanations, results, and run instructions. Store generated model binaries according to repository rules; do not commit ignored artifacts or datasets.

**Done when:** a fresh environment can prepare data, reproduce evaluation, load the model, and return a validated `/risk` response using the documented contract. M1 remains a screening and education component, not a diagnostic service.

**Completion record:** 8 December 2026. User authorized thirteen-feature Logistic Regression over the provisional seven-feature recommendation, with compact Logistic Regression as comparison. Models/calibration/thresholds frozen before test access. Extended final-test AP 0.5460, ROC-AUC 0.7429, recall 81.24%, precision 47.50%, specificity 55.35%; younger-adult recall only 26.0%, so research-use limitations are prominent. 95 tests passed; final notebook executed; model reload and portable API prediction validated. See [M1_FINAL_REPORT.md](M1_FINAL_REPORT.md), [05_m1_final.ipynb](05_m1_final.ipynb) and the module model card. The test set is now consumed. Docker verification is complete and the API is running locally on port 8000. Teammate review and any remote deployment remain pending; no publication or commit was made.

## Working rules

- Experiments belong in `notebooks/dayan/`; reusable code belongs in `src/glucoplan/screening/`.
- Work on `ospanov/m1-screening`; use a pull request for integration. Shared API and dependency changes need teammate review.
- Do not commit raw/processed datasets or personal health data.
- Keep weights, IDs, cohort flags, and labels out of the predictor matrix.
- Record dependency versions and random seeds for reproducibility.
- Update this plan's status and completion evidence as work finishes. A written plan does not mean a stage has been implemented.
