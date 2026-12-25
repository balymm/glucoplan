# M1 extended feature experiment

Research contract: `m1-extended-v1`, 8 December 2026. Extends the initial profile experiment without replacing its source data, cohort rules, or reserved split. This is a retrospective research comparison, not a released prediction API.

## Fixed comparison before model fitting

Compare three input sets on the **same 8,732 development participants and five saved outer folds**:

| Set | Raw inputs | Purpose |
|---|---|---|
| Compact | Age, recorded sex, BMI, waist | Four-feature reference, retuned under the same budget |
| Questionnaire | Compact + hypertension history, cigarette status, daily sitting time | Seven-feature profile/survey model |
| Extended | Questionnaire + six day-one nutrient totals | Thirteen-feature survey/diet model |

Each set uses Logistic Regression, Random Forest, LightGBM, XGBoost and CatBoost. Three candidate settings per model and three release/label-stratified inner folds are used within each of the five outer folds. For Logistic Regression, compare C=0.1, 1 and 10; for trees, reuse the three prespecified Stage 5 settings. No new feature or hyperparameter is selected after viewing the reserved test set.

Primary comparison is mean outer-fold average precision. Also report pooled OOF AP, ROC-AUC, probability diagnostics and selected-cutoff metrics. Thresholds are chosen from each model's development OOF scores, so threshold-dependent figures are optimistic. Bootstrap comparisons are paired by participant and release/label strata. Correlated features are not removed after inspecting validation performance. This experiment tests additional information, not whether more columns inherently help.

For a development-only recommendation, shortlist combinations within 0.01 of the highest mean outer-fold AP, prefer the smaller raw feature set, then prefer Logistic Regression, Random Forest, XGBoost, LightGBM and CatBoost in that order. This practical simplicity rule is not a statistical equivalence test. Save any recommendation separately from the previous compact artifact; it is not a final model promotion.

Do not silently promote the best development row to a deployable model. Repeated feature/model selection can overfit development results. Calibration and a final frozen choice must be resolved before the one-time final test evaluation. The prior compact artifact remains preserved and is provisional until this extension is assessed.

## Fields and normalization

The four compact inputs retain the initial contract definitions and remain required/complete. Additional fields can be missing; retain participants rather than making different complete-case cohorts for different feature sets.

| Added feature | NHANES field(s) | Definition |
|---|---|---|
| `hypertension_history` | BPQ020 | 1 if told by a clinician of high blood pressure; 0 if no; refused, unknown, missing or unexpected codes become missing |
| `cigarette_status` | SMQ020, SMQ040 | 0: fewer than 100 lifetime cigarettes; 1: at least 100, now not smoking; 2: at least 100, now smoking every/some days; unresolved answers become missing |
| `sitting_minutes_day` | PAD680 | Typical daily sitting time excluding sleep, in minutes; keep 0-1439; refusal/don't-know codes 7777/9999 and invalid values become missing |
| `daily_kcal` | DR1TKCAL | Day-one recalled energy, kcal |
| `daily_carbs_g` | DR1TCARB | Day-one carbohydrate, grams |
| `daily_protein_g` | DR1TPROT | Day-one protein, grams |
| `daily_fat_g` | DR1TTFAT | Day-one total fat, grams |
| `daily_fibre_g` | DR1TFIBE | Day-one dietary fibre, grams |
| `daily_sugars_g` | DR1TSUGR | Day-one total sugars, grams; not added sugars |

Use nutrient values only for reliable recalls (`DR1DRSTZ=1`) and finite nonnegative values. Reliable zero intakes are possible according to the dietary codebooks, so preserve zeros. Missing or unreliable recalls produce missing nutrient features, not participant exclusion or zero intake. A single recalled day is not usual long-term intake and is not a specific meal's glucose response.

Smoking category 0 does not mean a person has never tried a cigarette or currently uses no tobacco. A missing SMQ040 is structurally expected after SMQ020=no and supports the fewer-than-100 category; unknown SMQ020 must not be treated as no. Preserve raw responses and recall quality in a development-only audit table.

Numeric missing values use **training-fold medians with missing indicators**. Categories use a fixed explicit unknown code -1, followed by one-hot encoding for Logistic Regression/RF/LightGBM/XGBoost, or string categories explicitly passed to CatBoost. Imputation, indicators, scaling and encoding are fitted separately in each inner/outer training fold. Scale numeric features for Logistic Regression only. No median is computed on all development data before validation. Indicators increase the encoded dimension beyond the raw feature count.

## Source compatibility and exclusions

The official codebooks were checked for both releases:

| Component | Pre-pandemic | 2021-2023 |
|---|---|---|
| Blood pressure history | [P_BPQ](https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2017/DataFiles/P_BPQ.htm) | [BPQ_L](https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2021/DataFiles/BPQ_L.htm) |
| Cigarettes | [P_SMQ](https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2017/DataFiles/P_SMQ.htm) | [SMQ_L](https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2021/DataFiles/SMQ_L.htm) |
| Sitting time | [P_PAQ](https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2017/DataFiles/P_PAQ.htm) | [PAQ_L](https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2021/DataFiles/PAQ_L.htm) |
| Day-one diet totals | [P_DR1TOT](https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2017/DataFiles/P_DR1TOT.htm) | [DR1TOT_L](https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2021/DataFiles/DR1TOT_L.htm) |

The sitting-time question and units are shared, but leisure exercise questions changed: earlier questions include days with activity sustained at least ten minutes; newer leisure-frequency questions use different formats. Do not directly merge these as equivalent activity measures. Family history is unavailable in 2021-2023 and is excluded. No diabetes labs, diabetes diagnosis/treatment answers, special-diabetic-diet flags, or administrative variables are predictors. Hypertension history is an explicitly allowed non-diabetes questionnaire item.

Dietary recall mode changed from an in-person day-one interview before the pandemic to telephone collection 3-7 days after the examination in 2021-2023. This limits cross-release comparability and real-time screening claims: day-one recall is not consistently available at the instant the HbA1c sample is collected. Treat this as concurrent/nearby retrospective association, not prospective prediction or evidence that nutrients caused the label. Changes in behavior after prior prediabetes advice can also affect associations.

Raw source files and a tracked checksum snapshot are separate from the original eight-file snapshot. The new prepared table contains development participants only. Final test keys are never normalized, imputed, summarized or predicted in this extension.

The primary comparison remains unweighted and describes the selected cohort. Dietary files supply day-one weights `WTDRD1PP` and `WTDRD1`; preserve them for audit, not as features. The imputed full cohort includes dietary nonrespondents, so neither a simple switch to dietary weights nor reuse of the old phlebotomy weights establishes representative diet-model performance. No population-weighted dietary estimate is claimed.

## Practical inference limits

Hypertension history, cigarette status and sitting time can be asked directly. The six nutrient totals require a structured 24-hour food recall and nutrient calculation; ordinary users may not know their gram totals. Missing new inputs are supported by the experimental preprocessing, but an app still needs a defined recall workflow and input-quality checks. Do not substitute planned-meal nutrients for the previous-day recall used in training. Keep the compact model as a practical fallback unless extended inputs are genuinely available.
