# M1 Stage 2 data dictionary

Contract: `m1-profile-v1`. Definitions and exclusions are governed by [README.md](README.md). Official source URLs, schemas, byte sizes, retrieval metadata, and SHA-256 checksums are pinned in [nhanes_sources.json](nhanes_sources.json).

## Source variables retained for preparation

Each variable below exists with the same name in both selected releases unless a release-specific weight is indicated. SAS missing values become missing numeric values; questionnaire refusal and don't-know codes remain visible in the audit data and are handled per field, not by global numeric replacement.

| Variable | Component | Unit or coding | Role |
|---|---|---|---|
| `SEQN` | All | Positive integer participant identifier | Join key; never a predictor |
| `RIDSTATR` | DEMO | 1 interviewed only; 2 interviewed and examined | Exam eligibility |
| `RIDAGEYR` | DEMO | Age in whole years; 80 represents 80+ | Eligibility and age feature |
| `RIAGENDR` | DEMO | Source-coded 1 male, 2 female | Eligibility and categorical feature |
| `RIDEXPRG` | DEMO | 1 pregnant, 2 not pregnant, 3 cannot ascertain; public reporting limited to females 20-44 | Cohort flag; missing outside reporting group does not mean nonpregnant |
| `BMXHT` | BMX | Standing height, cm | BMI derivation; positive finite complete cases |
| `BMXWT` | BMX | Weight, kg | BMI derivation; positive finite complete cases |
| `BMXWAIST` | BMX | Waist circumference, cm | Positive finite complete-case predictor |
| `BMXBMI` | BMX | Published BMI, kg/m², rounded to one decimal | Consistency audit only |
| `LBXGH` | GHB | HbA1c, percent | Label derivation only; never imputed |
| `DIQ010` | DIQ | 1 diabetes, 2 no, 3 borderline, 7 refused, 9 don't know | Cohort selection; retain 2/3 |
| `DIQ160` | DIQ | 1 prediabetes, 2 no, 7 refused, 9 don't know | Cohort routing; skipped for borderline responses |
| `DIQ050` | DIQ | 1 taking insulin, 2 no, 7 refused, 9 don't know | Cohort selection; distinguish structural skip from no |
| `DIQ070` | DIQ | 1 taking diabetic pills, 2 no, 7 refused, 9 don't know | Cohort selection with documented routing |
| `SDMVSTRA` | DEMO | Masked survey stratum | Survey analysis metadata only |
| `SDMVPSU` | DEMO | Masked survey PSU | Survey analysis metadata only |
| `WTMECPRP` | P_DEMO only | Pre-pandemic examination sample weight | Release-specific analysis metadata |
| `WTPH2YR` | GHB_L only | 2021-2023 phlebotomy sample weight | Release-specific blood-analyte analysis metadata |

The preparation step checks required columns and unique integer IDs before merging. It retains only the necessary source columns above; the source manifest records the full original schemas. It does not require `BMXBMI` to be nonmissing for inclusion because BMI is derived from measured height and weight.

## Derived features and labels

| Field | Definition |
|---|---|
| `release` | `2017_march_2020` or `2021_2023`; part of the audit key |
| `age_topcoded` | `min(RIDAGEYR, 80)` |
| `sex_nhanes` | Unchanged `RIAGENDR`; encode categorically during model fitting |
| `bmi` | `BMXWT / (BMXHT / 100) ** 2`, unrounded |
| `waist_cm` | Unchanged `BMXWAIST` |
| `elevated_hba1c` | 0 when valid `LBXGH < 5.7`; 1 when valid `LBXGH >= 5.7`; missing for invalid labels |
| `analysis_weight` | Release's original weight, without pooling or normalization |
| `weight_source` | Name of the original weight column |

`features.csv` contains exactly four ordered columns: `age_topcoded`, `sex_nhanes`, `bmi`, `waist_cm`. `targets.csv` contains `release`, `SEQN`, `elevated_hba1c` in exactly the corresponding row order. Keep these files together and apply identical row indexing when splitting. `manifest.json` records both hashes to bind this pairing.

## Audit and report fields

`cohort_audit.csv` contains all merged DEMO participants, including excluded participants. Raw label and eligibility fields belong only in this audit table, not in a model matrix.

| Field or family | Meaning |
|---|---|
| `exclude_<step>` | Independent boolean failure flag for a contract step, even if an earlier step already excluded the record |
| `first_exclusion` | First failed step in contract order, or `included` |
| `included` | True only when every check passes |
| `insulin_not_asked` | Missing insulin answer with no/borderline diabetes diagnosis; retained as structural skip |
| `pills_not_asked` | Missing pill answer with no diabetes and no prediabetes; retained as structural skip |
| `pregnancy_not_publicly_reported` | Missing public pregnancy status outside the female 20-44 reporting group |
| `routing_insulin_unexpected_populated` | Insulin answer present despite no/borderline diabetes routing |
| `routing_pills_unexpected_populated` | Pill answer present despite no diabetes and no prediabetes |
| `routing_prediabetes_unexpected_populated` | Prediabetes answer present despite borderline diagnosis routing |
| `routing_pills_expected_missing` | Pill question should be asked, but the answer is missing |
| `pregnancy_unexpected_populated` | Pregnancy status present outside its reporting group |
| `bmi_published_difference` | Derived BMI minus published rounded BMI |
| `bmi_rounding_mismatch` | Both BMI values valid and their absolute difference exceeds 0.051 kg/m² |

`cohort_flow.csv` records entered, sequentially excluded, and remaining counts per release and step. `join_audit.csv` records matches and missing component rows from one-to-one left joins onto DEMO. Missing component rows can be expected because of age and exam eligibility; orphan IDs absent from DEMO cause failure.

`missingness.csv` reports literal missing values, not every invalid or refusal code. Populations are all merged participants, examined adults with valid sex and age, participants passing through label eligibility before measurement checks, and the final included cohort. Use exclusion flags to assess invalid/special questionnaire responses separately.

`manifest.json` records package versions, pipeline and source-lock hashes, sources, output hashes, class counts, and anomaly totals. All reported class fractions are unweighted sample fractions, not population prevalence estimates.

## Separate survey and diet extension

The fields above continue to describe the original complete-case profile contract. The extension does not rewrite those tables or their manifest. Its field definitions, normalization, missing-value handling and practical limitations are specified in [EXTENDED_CONTRACT.md](EXTENDED_CONTRACT.md).

The extension's `development_features.csv` contains only the saved development keys, labels, folds, original four inputs, and nine new raw features. `source_audit.csv` preserves the additional source values and release-specific dietary weights; these source/status/weight columns are not predictors. `development_missingness.csv` reports fractions missing in the normalized raw features before training-fold imputation. `join_audit.csv` records source matches for development participants. New raw SAS special codes are retained in the audit but mapped to missing in model-facing fields as specified by the extension contract.

The comparison's OOF prediction columns are `<feature_set>__<model>`. `fold_metrics.csv` contains one row per feature set, model and outer fold. `metrics.csv` separates pooled OOF-selected cutoffs from fixed-0.5 cutoffs. `parameters.json` preserves all 75 outer-fold parameter choices. Bootstrap intervals compare feature increments on the same sampled participants. No imputed development-wide table is used to generate validation predictions.
