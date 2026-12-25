# M1 screening prediction contract

Owner: Ospanov Dayan

Contract: `m1-profile-v1`

Status: specification finalized on 7 December 2026; implemented, frozen and evaluated once on the locked test set on 8 December 2026 (see [Final frozen research prototype](#final-frozen-research-prototype)). Sections up to Stage 5 are kept as written at each stage.

## Task and intended use

Estimate the probability that an adult's **current measured HbA1c is at least 5.7%**, using a non-laboratory profile. The primary cohort excludes reported diabetes and reported insulin or diabetic-pill use under the rules below. Known prediabetes is allowed.

This is an HbA1c-based screening task, not a clinical diagnosis, a forecast of future diabetes, identification of diabetes type, or a prediction of a meal's glucose response. A positive screen supports seeking clinical assessment; a negative screen does not establish absence of diabetes.

The initial experiment uses age, dataset-recorded sex, BMI, and waist circumference. Activity, family history, hypertension, and diet require separate feature contracts after checking cross-release availability. The CDC-score comparison may require additional questionnaire fields; keep those separate from the initial model's predictor allowlist.

## Verified source files

The following official codebooks were checked on 7 December 2026. Variable names needed for this contract are shared across these releases; this does not establish that their distributions or sample designs are interchangeable.

| Component | 2017-March 2020 pre-pandemic | August 2021-August 2023 |
|---|---|---|
| Demographics | [P_DEMO](https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2017/DataFiles/P_DEMO.htm) | [DEMO_L](https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2021/DataFiles/DEMO_L.htm) |
| Body measurements | [P_BMX](https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2017/DataFiles/P_BMX.htm) | [BMX_L](https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2021/DataFiles/BMX_L.htm) |
| HbA1c | [P_GHB](https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2017/DataFiles/P_GHB.htm) | [GHB_L](https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2021/DataFiles/GHB_L.htm) |
| Diabetes questionnaire | [P_DIQ](https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2017/DataFiles/P_DIQ.htm) | [DIQ_L](https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2021/DataFiles/DIQ_L.htm) |

Use the combined pre-pandemic release; do not also append its constituent 2017-2018 sample. Join components on `SEQN` within a release and preserve `(release, SEQN)` as the audit key. Require one row per audit key.

## Label

`LBXGH` is measured glycohemoglobin in percent. Create:

```text
elevated_hba1c = 0 if LBXGH < 5.7
elevated_hba1c = 1 if LBXGH >= 5.7
```

Exclude missing, non-finite, or nonpositive labels; never impute HbA1c. Keep the original value in an audit table, not in the model feature table. Do not round the lab result before applying the threshold.

[CDC guidance](https://www.cdc.gov/diabetes/diabetes-testing/prediabetes-a1c-test.html) lists below 5.7% as normal, 5.7-6.4% as prediabetes, and at least 6.5% as diabetes. Combining the latter ranges is a project decision. A single survey measurement supplies a research label, not a confirmed clinical diagnosis. HbA1c can also be affected by conditions such as anemia, pregnancy, and certain blood disorders; this contract does not claim to resolve all such interference.

## Feature dictionary and validation

| Request field | NHANES source | Required validation | Model transformation |
|---|---|---|---|
| `age_years` | `RIDAGEYR` | Integer at least 20 | `age_topcoded = min(age_years, 80)` |
| `sex_nhanes` | `RIAGENDR` | Integer `1` (male) or `2` (female), matching source coding | Categorical encoding fitted inside training folds |
| `height_cm` | `BMXHT` | Finite number greater than zero | Used to derive BMI |
| `weight_kg` | `BMXWT` | Finite number greater than zero | Used to derive BMI |
| `waist_cm` | `BMXWAIST` | Finite number greater than zero | Used directly |

The codebook labels `RIAGENDR` as gender and provides only the two listed codes. `sex_nhanes` refers to this recorded variable; do not infer it from a name, silently map unsupported responses, or claim that the dataset represents additional categories.

Both releases top-code age at 80. Preserve the 80-or-older group in training and apply the same cap at inference; exact age differences within this group cannot be learned.

Compute `bmi = weight_kg / (height_cm / 100) ** 2` without rounding, identically in training and inference. Published `BMXBMI` is rounded to one decimal place; retain it only for a consistency audit. Height and weight are request fields, not additional predictors after deriving BMI.

**Ordered predictor allowlist:** `age_topcoded`, `sex_nhanes`, `bmi`, `waist_cm`. Fail if any other column enters the predictor matrix.

V1 uses complete cases for these inputs in training and requires every input at inference. Do not silently impute missing required inputs. Record complete-case exclusions and assess resulting selection bias during EDA. Reject nulls, booleans masquerading as numbers, invalid categories, non-finite values, and nonpositive measurements. Positive values alone do not establish plausible measurements: Stage 3 must document training-derived support checks before deployment, using development data only.

NHANES body measurements were collected by trained technicians. Performance with user-entered measurements, and transfer from US participants to Almaty users, remain unvalidated.

## Training cohort rules

These are project choices informed by the codebooks, not CDC-recommended cohort exclusions. Apply in the listed order and record sequential exclusion counts and separate audit flags. Treat SAS missing values as missing; do not convert all numeric special codes globally, because meanings depend on the variable.

1. **Exam and age:** require `RIDSTATR = 2`, valid `RIAGENDR` in `{1, 2}`, and `RIDAGEYR >= 20`.
2. **Pregnancy:** exclude `RIDEXPRG = 1` wherever present. For recorded females aged 20-44, require `RIDEXPRG = 2`; exclude `3` (cannot ascertain) and missing. Outside that reporting group, missing pregnancy status is structurally expected and does not exclude someone by itself. Do not mark these records as confirmed nonpregnant. Pregnancy status is publicly released only for women 20-44; the BMX codebooks also state that body measurements for pregnant participants outside this range are withheld. Requiring complete body measurements provides an additional filter, not proof of pregnancy absence.
3. **Reported diabetes:** keep `DIQ010` in `{2, 3}` only: `2` means no and `3` means borderline. Exclude `1` (yes), `7` (refused), `9` (don't know), missing, and unexpected codes. The question excludes diabetes during pregnancy. A borderline answer is not a positive training label: the label still comes exclusively from `LBXGH`.
4. **Prediabetes routing:** when `DIQ010 = 2`, require `DIQ160` in `{1, 2}` to resolve oral-medication eligibility. When `DIQ010 = 3`, `DIQ160` can be structurally missing because the questionnaire routes past it; accept missing or valid `{1, 2}`, but exclude explicit unknown/refused or unexpected codes. Known prediabetes is retained and never used as a predictor.
5. **Reported insulin:** exclude `DIQ050 = 1` or explicit unknown/refused/unexpected answers. Accept `2`. For otherwise eligible records with `DIQ010` in `{2, 3}`, a missing `DIQ050` is compatible with the documented routing past the insulin question; preserve it as `not_asked`, not an observed no. Report unexpected populated values for a routing audit.
6. **Diabetic pills:** the questionnaire's `DIQ065` routing asks `DIQ070` when `DIQ010` is yes/borderline or `DIQ160` is yes. In the retained cohort, require `DIQ070 = 2` whenever `DIQ010 = 3` or `DIQ160 = 1`. For `DIQ010 = 2` and `DIQ160 = 2`, accept a missing `DIQ070` as a structural skip, or an explicit `2`. Always exclude `1`, `7`, `9`, or unexpected values; an expected-but-missing answer is excluded. Preserve structural skips separately.
7. **Label and measurements:** require valid `LBXGH` and all inputs under the validation rules above.

The questionnaire rules refer specifically to reported insulin and diabetic pills. They do **not** establish absence of every glucose-lowering medicine, other injectable treatment, or unreported use. Do not describe the cohort as comprehensively medication-free. A broader medication exclusion would require a versioned extension using prescription data and drug classification.

## Inference eligibility fields

The eventual `/risk` request also contains eligibility fields, excluded from the predictor matrix:

- `known_diabetes`: required boolean; must be `false`. Ask about diagnosed diabetes other than during pregnancy. Known prediabetes alone does not set this field to true.
- `taking_insulin`: required boolean; must be `false`.
- `taking_diabetic_pills`: required boolean; must be `false`.
- `pregnancy_status`: required enum `not_pregnant`, `pregnant`, `unknown`, or `not_applicable`. For `sex_nhanes = 2`, require `not_pregnant`; for `sex_nhanes = 1`, require `not_applicable`. Do not infer nonpregnancy from missing public NHANES status.

Unknown eligibility must be resolved rather than guessed. Reject ineligible/unknown requests without a model score and return a field-specific reason. Eligibility checks occur before the model call. Dataset routing cannot be copied into a user questionnaire as a claim that an unasked treatment question was answered no.

## Output contract

| Field | Meaning |
|---|---|
| `probability_elevated_hba1c` | Model estimate in `[0, 1]` for the defined target in the eligible population |
| `screen_positive` | `probability_elevated_hba1c >= threshold` |
| `threshold` | Frozen decision threshold selected with development/validation data |
| `model_version` | Identifier binding model, preprocessing, calibration, and threshold |
| `contract_version` | `m1-profile-v1` |

Check probability calibration before release; calibration and threshold selection must not use the final test set. Do not interpret the score as the probability of developing diabetes in a future period, or as a validated probability for Kazakhstan. Do not expose a three-class diagnosis from this binary model.

Example request:

```json
{
  "age_years": 45,
  "sex_nhanes": 1,
  "height_cm": 175.0,
  "weight_kg": 85.0,
  "waist_cm": 100.0,
  "known_diabetes": false,
  "taking_insulin": false,
  "taking_diabetic_pills": false,
  "pregnancy_status": "not_applicable"
}
```

Illustrative response only; these numbers are not a model result or a selected threshold:

```json
{
  "probability_elevated_hba1c": 0.62,
  "screen_positive": true,
  "threshold": 0.40,
  "model_version": "illustration-only",
  "contract_version": "m1-profile-v1"
}
```

## Data preparation and evaluation handoff

- Preserve `release`, `SEQN`, labels, diagnosis/treatment fields, pregnancy flags, sample weights, `SDMVSTRA`, and `SDMVPSU` in audit/analysis tables only. Exclude all lab, diagnosis, medication, and administrative fields from predictors by using the allowlist.
- Retain `WTMECPRP` for the pre-pandemic exam sample and `WTPH2YR` for the 2021-2023 blood-analyte analysis. GHB_L specifically recommends the phlebotomy weight; using the generic DIQ exam-weight note alone would miss this. Define pooled weighting and weighted evaluation in Stage 3; do not concatenate weights and claim a representative pooled estimate.
- Compare the CDC score, Logistic Regression, Random Forest, and XGBoost. Report recall, precision, F1, PR-AUC, ROC-AUC, confusion matrices, calibration, and SHAP explanations. Keep participant partitions fixed and preprocessing within training folds.
- Before training, verify the downloaded files against these codebooks and publish cohort counts, routing anomalies, and missingness. Codebook compatibility alone is not a completed data audit.
- Stage 1 is complete as a specification. Stage 2 owns downloads and cohort construction; Stage 3 owns data-supported input checks and evaluation choices. No trained model, endpoint, threshold, or performance claim exists yet.

## Run Stage 2

From the repository root in PowerShell, using the project's virtual environment:

```powershell
.\.venv\Scripts\python.exe src/glucoplan/screening/prepare_data.py --download
```

Only missing files are downloaded. Files are checked against the pinned SHA-256 hashes in [nhanes_sources.json](nhanes_sources.json); a changed official file requires review before updating the pin. The downloader validates SAS format, columns, and participant keys before caching. It never silently refreshes existing source files.

To rebuild offline from the verified cache:

```powershell
.\.venv\Scripts\python.exe src/glucoplan/screening/prepare_data.py
```

Optional `--raw-dir` and `--output-dir` arguments select alternate directories. Defaults are `data/raw/nhanes_m1/` and `data/processed/m1/`. A run regenerates the named derived outputs in the output directory. Both default data directories are ignored by Git. Required packages are pandas, NumPy, and requests, already listed in the repository requirements. Exact versions for a run are recorded in its manifest.

Outputs are `features.csv`, `targets.csv`, `cohort_audit.csv`, `cohort_flow.csv`, `join_audit.csv`, `missingness.csv`, and `manifest.json`. Read the [data dictionary](DATA_DICTIONARY.md) before consuming them. Read the [Stage 2 completion report](../../../notebooks/dayan/M1_STAGE2_REPORT.md) for actual cohort counts and validation evidence.

Run the targeted tests:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_m1_prepare_data.py -q
```

## Stage 3 development data and evaluation

Run the split lock and development-only aggregate summaries:

```powershell
.\.venv\Scripts\python.exe src/glucoplan/screening/stage3.py
```

The reserved split contains 8,732 development and 2,183 test participants. Five validation folds are fixed within development data. Assignments are bound to the Stage 2 outputs and [evaluation configuration](evaluation_config.json); changed inputs fail verification rather than silently producing a new split.

Read [EVALUATION_PROTOCOL.md](EVALUATION_PROTOCOL.md) before training. It defines preprocessing within folds, nested tuning, metrics, calibration, thresholds, subgroup reporting, weighting, and uncertainty. The [executed notebook](../../../notebooks/dayan/01_m1_eda.ipynb) and [Stage 3 report](../../../notebooks/dayan/M1_STAGE3_REPORT.md) contain development-only findings. Optional notebook execution tools are pinned in [requirements-notebook.txt](requirements-notebook.txt).

Stage 3 performs no model fitting. Test data is reserved for final evaluation; previously viewed Stage 2 integrity summaries are acknowledged in the protocol. The initial predictors remain age, source-coded sex, BMI and waist.

## Stage 4 baselines

Run `.\.venv\Scripts\python.exe src/glucoplan/screening/baselines.py` for development-only five-fold OOF evaluation and 1,000 bootstrap replicates. Outputs live in ignored `data/processed/m1/stage4/`; no reserved test predictions or final deployable model are generated.

The dummy uses no personal features. Standard and balanced Logistic Regression use **age, source-coded sex, BMI and waist**, with scaling/encoding inside each training fold. The **reduced CDC-inspired score** uses age, sex and BMI; it is not the full official CDC questionnaire. Missing questionnaire components prevent the full two-release comparison. See the [Stage 4 report](../../../notebooks/dayan/M1_STAGE4_REPORT.md) for feature definitions, limitations, metrics and operating cutoffs, and the [executed notebook](../../../notebooks/dayan/02_m1_baselines.ipynb) for tables, coefficients and plots.

## Stage 5 stronger models

Random Forest, LightGBM, XGBoost and CatBoost are compared on the same **age, source-coded sex, BMI and waist** inputs with small nested searches. SMOTENC and sigmoid calibration are supplementary experiments. No additional features or final test evaluation are included. The simplicity rule retains Logistic Regression despite CatBoost's small lead in mean fold AP.

Stage 5 uses Python 3.13 in `.venv-models` for CatBoost compatibility; the original `.venv` is preserved. Setup versions are pinned in [requirements-models.txt](requirements-models.txt). Run `.\.venv-models\Scripts\python.exe src/glucoplan/screening/strong_models.py`, then execute [03_m1_models.ipynb](../../../notebooks/dayan/03_m1_models.ipynb) in that environment for supplementary analyses. The [Stage 5 report](../../../notebooks/dayan/M1_STAGE5_REPORT.md) gives setup commands, exact search settings, results, uncertainty and limitations. The local development-fit artifact and threshold live under ignored `data/processed/m1/stage5/`; final test evaluation and API packaging remain Stage 6 work.

## Survey and diet extension

The original proposal's survey/diet component is evaluated separately under [EXTENDED_CONTRACT.md](EXTENDED_CONTRACT.md). The earlier Stage 5 report covers only four profile features; it does not complete the broader feature comparison by itself.

The new experiment compares **4 compact**, **7 questionnaire**, and **13 survey/diet** inputs using the same 8,732 development participants, labels and folds. Added fields are hypertension history, cigarette status, sitting minutes, and six day-one nutrient totals. New missing inputs are handled inside training folds; the original cohort and test assignment are preserved. Features such as diabetes labs/diagnosis, family history unavailable across releases, and incompatible exercise questions remain excluded.

First download and prepare the additional public files:

```powershell
.\.venv-models\Scripts\python.exe src/glucoplan/screening/extended_features.py --download --prepare-only
```

Then run the nested comparison and execute its notebook:

```powershell
.\.venv-models\Scripts\python.exe src/glucoplan/screening/extended_features.py
```

The [extended-feature notebook](../../../notebooks/dayan/04_m1_extended_features.ipynb) produces paired uncertainty and release/observed-diet sensitivity checks. New raw files are cached in ignored `data/raw/nhanes_m1_extended/`; development-only prepared data and results are in ignored `data/processed/m1/extended/`. [extended_sources.json](extended_sources.json) pins the eight new source files. No new test features are prepared and no final artifact is promoted by this comparison.

The [extension completion report](../../../notebooks/dayan/M1_EXTENDED_FEATURES_REPORT.md) gives all results and limitations. Thirteen-feature Logistic Regression has the best mean fold AP (0.5422 versus 0.5199 for the compact reference); the fewer-inputs-within-0.01 rule provisionally recommends seven-feature Random Forest (0.5395). Final model availability/calibration decisions must consider this extension before opening the reserved test set.

## Final frozen research prototype

The user authorized finalizing thirteen-feature Logistic Regression and compact Logistic Regression as its practical comparison. Both are now sigmoid-calibrated, development-fit portable sklearn pipelines. This explicit choice supersedes the provisional fewer-input extension recommendation. Model settings and thresholds were frozen before once-only reserved-test evaluation; the test set is now consumed and must not guide another tuning round.

Extended final-test results: AP **0.546**, ROC-AUC **0.743**, recall **81.2%**, precision **47.5%**, specificity **55.3%**. Important limitation: recall is only **26.0% at ages 20-39**, while older-adult specificity is very low. This is a local research prototype, not clinical validation or validation for Almaty.

Read [MODEL_CARD.md](MODEL_CARD.md), [final report](../../../notebooks/dayan/M1_FINAL_REPORT.md), [executed final notebook](../../../notebooks/dayan/05_m1_final.ipynb), and [API instructions](../api/README.md). The immutable freeze, artifacts, cached predictions and access ledger are under ignored `data/processed/m1/final/`. Pinned final tooling is in [requirements-final.txt](requirements-final.txt); minimal runtime dependencies are in [requirements-api.txt](requirements-api.txt).

The `finalize_m1` module has `prepare`, `explain` and `evaluate` commands. An existing freeze prevents silent refitting, and completed evaluation reuses cached predictions rather than making new test predictions. `/risk` validates inputs, verifies artifacts and reports its selected variant and limitations. Docker image build/startup and live endpoint checks are verified. The local service is available at `http://127.0.0.1:8000/docs`, with models mounted read-only. The other routes are described in the API instructions.
