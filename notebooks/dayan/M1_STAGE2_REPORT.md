# M1 Stage 2 completion report

Owner: Ospanov Dayan

Completed: 7 December 2026

Contract: `m1-profile-v1`

Stage 2 downloaded all eight official NHANES files, verified the contracted fields, merged components by participant, and constructed the complete-case cohort. The resulting tables are ready for Stage 3 split design and EDA. No model has been trained and no test set has been selected.

## Cohort counts

Counts and positive fractions below are unweighted sample summaries, not population prevalence estimates. A positive label means measured HbA1c >= 5.7%.

| Release | DEMO rows | Included | Negative | Positive | Positive fraction |
| --- | --- | --- | --- | --- | --- |
| 2017_march_2020 | 15560 | 6317 | 4098 | 2219 | 35.13% |
| 2021_2023 | 11933 | 4598 | 3191 | 1407 | 30.60% |
| Total | 27493 | 10915 | 7289 | 3626 | 33.22% |

## Sequential cohort flow

Each exclusion count applies only to participants remaining after earlier steps. Independent flags for every rule are also retained in the audit table.

| Release | Step | Entered | Excluded | Remaining |
| --- | --- | --- | --- | --- |
| 2017_march_2020 | exam_age_sex | 15560 | 7016 | 8544 |
| 2017_march_2020 | pregnancy | 8544 | 146 | 8398 |
| 2017_march_2020 | reported_diabetes | 8398 | 1322 | 7076 |
| 2017_march_2020 | prediabetes_routing | 7076 | 11 | 7065 |
| 2017_march_2020 | insulin | 7065 | 0 | 7065 |
| 2017_march_2020 | diabetic_pills | 7065 | 102 | 6963 |
| 2017_march_2020 | label | 6963 | 362 | 6601 |
| 2017_march_2020 | measurements | 6601 | 284 | 6317 |
| 2021_2023 | exam_age_sex | 11933 | 5869 | 6064 |
| 2021_2023 | pregnancy | 6064 | 69 | 5995 |
| 2021_2023 | reported_diabetes | 5995 | 868 | 5127 |
| 2021_2023 | prediabetes_routing | 5127 | 10 | 5117 |
| 2021_2023 | insulin | 5117 | 0 | 5117 |
| 2021_2023 | diabetic_pills | 5117 | 87 | 5030 |
| 2021_2023 | label | 5030 | 236 | 4794 |
| 2021_2023 | measurements | 4794 | 196 | 4598 |

## Missing values among examined adults

These counts are before later cohort exclusions. Values can overlap within participants; do not add them to estimate excluded participants.

| Release | Variable | Adults | Missing | Missing fraction |
| --- | --- | --- | --- | --- |
| 2017_march_2020 | BMXHT | 8544 | 149 | 1.74% |
| 2017_march_2020 | BMXWT | 8544 | 142 | 1.66% |
| 2017_march_2020 | BMXWAIST | 8544 | 489 | 5.72% |
| 2017_march_2020 | LBXGH | 8544 | 463 | 5.42% |
| 2021_2023 | BMXHT | 6064 | 67 | 1.10% |
| 2021_2023 | BMXWT | 6064 | 81 | 1.34% |
| 2021_2023 | BMXWAIST | 6064 | 302 | 4.98% |
| 2021_2023 | LBXGH | 6064 | 297 | 4.90% |

## Routing and integrity findings

- All eight files match their pinned SHA-256 checksums and required schemas. Every component has unique participant IDs. One-to-one left joins preserve all DEMO rows; no component IDs are absent from DEMO.
- Zero unexpected populated questionnaire-routing fields were found, and zero published-versus-derived BMI rounding mismatches were found.
- Each release has two records with a missing diabetic-pill answer where the question should have been asked. None survives the final cohort rules. Independent flags retain these cases even when an earlier exclusion removed them.
- Every included record has a structurally skipped insulin question. These values remain missing with `insulin_not_asked = true`; they have not been rewritten as observed no answers.
- The public pregnancy-reporting limitation remains: missing status outside females aged 20-44 is not evidence of nonpregnancy. The contract and audit flags preserve that distinction.
- Final predictor values are complete and finite. Labels exactly match the unrounded HbA1c threshold. Features and targets have matching participant order, and the feature export contains only the four allowed predictors.
- Original release-specific weights and survey design fields are retained for Stage 3. No pooled weighting or population inference has been performed.

## Files and reproducibility

Implementation: [prepare_data.py](../../src/glucoplan/screening/prepare_data.py).

Definitions: [DATA_DICTIONARY.md](../../src/glucoplan/screening/DATA_DICTIONARY.md).

Pinned official URLs, schemas, byte sizes, checksums, and retrieval metadata: [nhanes_sources.json](../../src/glucoplan/screening/nhanes_sources.json).

Downloaded files and their provenance manifest are under `data/raw/nhanes_m1/`. Derived files are under `data/processed/m1/`. Both directories are ignored by Git; this report contains aggregate results only.

| Output | Purpose |
|---|---|
| `features.csv` | Four allowed predictors in fixed order |
| `targets.csv` | Aligned participant keys and binary target |
| `cohort_audit.csv` | All merged participants, source values, independent exclusion flags, and survey metadata |
| `cohort_flow.csv` | Sequential exclusions by release |
| `join_audit.csv` | Component match/missing counts |
| `missingness.csv` | Missingness across defined audit populations |
| `manifest.json` | Run environment, source hashes, output hashes, class counts, and integrity flags |

From the project root, reproduce with the existing cache:

```powershell
.\.venv\Scripts\python.exe src/glucoplan/screening/prepare_data.py
```

On a fresh checkout, add `--download` to fetch the pinned source files. See the module README for setup and custom paths.

## Validation evidence

- `python -m pytest -q`: **36 tests passed**. Tests cover label boundaries, exclusion rules, structural skips, age top-coding, BMI derivation, duplicate/orphan joins, invalid downloads, cache integrity, and separation of exported predictors from labels and audit fields.
- An offline rerun reproduced identical SHA-256 hashes for all six generated CSV tables. The run manifest timestamp changes by design.
- Independent checks of the real outputs confirmed 10,915 unique audit keys, row alignment, correct labels and BMI, finite predictors, and zero surviving exclusion flags.
- Git ignore checks confirm that raw XPT files and derived participant-level CSV files are excluded from version control.

Run environment:

| Package | Version |
| --- | --- |
| python | 3.15.2 |
| pandas | 3.1.2 |
| numpy | 2.5.5 |
| requests | 2.34.2 |

## Independent consistency recheck

Rechecked on 7 December 2026 without calling the preparation pipeline's loading, merging, or cohort-selection functions. The recheck read all eight original XPT files directly and independently reconstructed the contract rules for every participant. Existing data outputs were not regenerated or modified.

- All eight raw-file checksums, source row counts, and full schemas match the pinned snapshot. The six derived CSV checksums and row counts match the saved run manifest; pipeline and source-lock hashes also match.
- All 27,493 merged participants' retained source fields match their original XPT values, including missing values. No duplicate participant keys or cross-release `SEQN` overlap was found.
- Independent scalar eligibility checks reproduce every exclusion flag, first-exclusion reason, cohort inclusion decision, and sequential flow count.
- All 10,915 exported predictor rows and target rows match independently reconstructed participants and measurements. All 3,626 positive and 7,289 negative labels match the original HbA1c values. There are no duplicate predictor rows in this snapshot.
- All 168 missingness report rows have correct population sizes, missing counts, and fractions. Component match counts and release-level class summaries agree with the original files.
- Included participants have positive finite analysis weights, nonmissing survey-design fields, and valid contracted eligibility values. Published BMI agrees with BMI derived from original measurements within rounding tolerance.
- All 36 tests passed again.

Observed BMI spans approximately 11.12-82.04 kg/m². Both extremes agree with original height/weight and the published rounded BMI, so they are not introduced by the preparation pipeline. Source consistency does not establish clinical plausibility. Retain these records for now; investigate measurement extremes and any handling policy using development data in Stage 3. No outlier threshold was selected and no records were removed during this recheck.

**Result:** no source-to-output consistency errors found under contract `m1-profile-v1`. The existing limitations concerning reported treatment, pregnancy reporting, complete-case selection, and transfer to Almaty remain.

## Stage 3 handoff

Reserve the test set before feature selection, support-bound selection, model fitting, or calibration. Decide and document survey weighting and cross-release validation. Investigate complete-case and pregnancy-status selection effects using development data. Resolve additional questionnaire fields separately before implementing the CDC-score comparison or adding diet and activity features. The initial predictor matrix deliberately has no diet features.
