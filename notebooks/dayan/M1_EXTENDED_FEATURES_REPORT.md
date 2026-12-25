# M1 extended feature comparison

Owner: Ospanov Dayan

Completed: 8 December 2026

The survey/diet part of the original M1 proposal is now compared alongside the compact baseline. Added inputs improve development performance modestly, but the gain depends on model and feature set. All results use the same 8,732 development participants and saved folds; the reserved test set remains closed.

The earlier [Stage 5 report](M1_STAGE5_REPORT.md) covered four features only. It did not complete the broader feature experiment. This extension preserves those historical results and the previous model artifact rather than overwriting them.

## Features actually used

| Set | Raw feature count | Inputs |
|---|---|---|
| Compact | 4 | Age capped at 80, source-recorded sex, unrounded BMI, waist circumference |
| Questionnaire | 7 | Compact + hypertension history, cigarette-smoking status, typical daily sitting minutes |
| Extended | 13 | Questionnaire + day-one calories, carbohydrate, protein, total fat, dietary fibre, total sugars |

All five families (Logistic Regression, Random Forest, LightGBM, XGBoost, CatBoost) were trained with each set. The [contract and source mapping](../../src/glucoplan/screening/EXTENDED_CONTRACT.md) define exact NHANES fields, code handling, allowed inputs, units and inference limitations. The [source snapshot](../../src/glucoplan/screening/extended_sources.json) pins eight additional official files by SHA-256.

Family history is unavailable across both releases. Exercise questions changed, so only the common sitting-time question is included. Diabetes labs/diagnosis/treatment and special diabetic-diet flags remain excluded from predictors. Hypertension history is the explicitly approved non-diabetes survey item. HbA1c continues to define the target only.

## Fair comparisons and missing inputs

No participants were removed for new missing fields. Each model/set pair has three candidate settings, three release/label-stratified inner folds and five fixed outer folds: 675 candidate fits and 75 outer refits. Logistic Regression compares C=0.1, 1 and 10; the tree settings match the compact Stage 5 budget. The compact reference is rerun under the same feature-processing and tuning rules, so the table compares information on identical participants rather than changing cohorts or comparing against an differently tuned historical baseline.

Original four inputs remain complete. New numeric missing values use training-fold medians and missing indicators. Categories have a fixed unknown code before encoding; CatBoost receives categorical strings explicitly. Scaling is used only for Logistic Regression. All preprocessing is inside each inner/outer training pipeline. Encoded feature counts exceed raw counts because of indicators and categories; the notebook shows names from one outer training fold.

Reliable day-one zero intakes are retained. Unreliable/nonexistent recalls become missing, not zeros. Nutrient features are missing for approximately 7.2% of the earlier development release and 19.9% of the newer one. Hypertension history is missing for less than 0.1%, cigarette status for at most 0.14%, and sitting minutes for about 0.7-0.8%. These differences can carry collection/nonresponse information and may affect apparent gains.

## Mean outer-fold average precision

This is the prespecified primary comparison statistic; higher is better.

| Model | Compact 4 | Questionnaire 7 | Extended 13 |
|---|---|---|---|
| catboost | 0.5289 | 0.5392 | 0.5391 |
| lightgbm | 0.5219 | 0.5322 | 0.5339 |
| logistic | 0.5199 | 0.5298 | 0.5422 |
| random_forest | 0.5269 | 0.5395 | 0.5377 |
| xgboost | 0.5283 | 0.5379 | 0.5317 |

Logistic Regression improves from 0.5199 to 0.5298 with questionnaire inputs, then to 0.5422 with diet. The total gain is approximately 0.0223 AP. The added information is useful in this experiment, but it does not create a large performance jump or make complex models consistently superior.

Questionnaire inputs improve mean fold AP in all five tested families. Diet gives an additional gain to Logistic Regression, little clear benefit to LightGBM or CatBoost, and lower point estimates for Random Forest and XGBoost relative to their questionnaire runs. This is not evidence that diet cannot help other model settings: the search was deliberately compact.

## Paired uncertainty

The executed notebook uses 1,000 paired participant bootstraps stratified by release and label, recomputing the mean of the five fold AP values. The conditional 95% interval for Logistic Regression's questionnaire increment is approximately **0.0035-0.0161**, its diet increment **0.0075-0.0171**, and its total extended-minus-compact gain **0.0143-0.0303**.

These intervals condition on the fitted fold-specific models. They omit tuning/feature-selection uncertainty and the full NHANES survey design; they are not final test confidence intervals or proof of causal benefit. Fifteen increments are displayed, so avoid interpreting them as independent confirmatory hypothesis tests.

The initial notebook attempt timed out from repeatedly invoking a general AP scorer. A small [bootstrap helper](../../src/glucoplan/screening/bootstrap_ap.py) now reuses fixed rankings and handles tied scores with bootstrap multiplicities. Randomized tie/zero-count tests match sklearn's weighted average precision to 1e-12. The final notebook executed successfully with the same statistic and 1,000 replicates.

## Pooled probability metrics

| Set | Model | Pooled OOF AP | ROC-AUC | Brier score |
|---|---|---|---|---|
| compact | logistic | 0.5175 | 0.7222 | 0.1936 |
| compact | random_forest | 0.5123 | 0.7061 | 0.2048 |
| compact | lightgbm | 0.5145 | 0.7105 | 0.2094 |
| compact | xgboost | 0.5082 | 0.7070 | 0.2007 |
| compact | catboost | 0.5046 | 0.7086 | 0.2048 |
| questionnaire | logistic | 0.5275 | 0.7295 | 0.1915 |
| questionnaire | random_forest | 0.5071 | 0.7147 | 0.1960 |
| questionnaire | lightgbm | 0.5246 | 0.7198 | 0.2065 |
| questionnaire | xgboost | 0.5217 | 0.7190 | 0.2066 |
| questionnaire | catboost | 0.5105 | 0.7200 | 0.1948 |
| extended | logistic | 0.5399 | 0.7359 | 0.1896 |
| extended | random_forest | 0.5344 | 0.7269 | 0.1917 |
| extended | lightgbm | 0.5198 | 0.7182 | 0.2063 |
| extended | xgboost | 0.5121 | 0.7114 | 0.2036 |
| extended | catboost | 0.5095 | 0.7129 | 0.1991 |

Pooled AP differs from mean fold AP because it compares scores across separately fitted models. In particular, fold-specific class-weight choices can shift score scales. Do not hide this distinction: questionnaire Random Forest has strong mean fold AP but lower pooled AP than thirteen-feature Logistic Regression. Calibration and a final selection review are needed before promoting either recipe. All extended results here use raw probabilities; no new calibration experiment was run.

## Development recommendation and practical tradeoff

The best mean fold AP is thirteen-feature Logistic Regression (0.5422). Applying the recorded rule to prefer fewer raw inputs within 0.01 recommends **seven-feature Random Forest (0.5395)**. Its point estimate is only about 0.0027 lower and it does not require a detailed nutrient recall. This is a provisional development recommendation, not a calibrated final artifact or statistical equivalence claim.

If a structured food diary is actually available, thirteen-feature Logistic Regression is a credible alternative: it has the best mean fold AP and pooled probability metrics in this experiment. Do not change the declared selection criterion simply because one summary looks better. Resolve the practical input workflow and probability calibration before the final frozen recipe.

No model was promoted over the preserved compact artifact. Stage 6 must incorporate this extension when settling the final model, calibration, threshold, inference validation and held-out evaluation. The old compact selection must not be presented as the final answer to the broader M1 study without considering these results.

## Sensitivity and limitations

The [executed extension notebook](04_m1_extended_features.ipynb) reports release-specific metrics and a sensitivity subset of **7,637 participants** with all six reliable diet fields observed. On that identical subset, Logistic Regression's pooled AP increases from approximately 0.514 (compact) to 0.523 (questionnaire) and 0.536 (extended). This suggests the gain is not solely an effect of imputing missing diet at prediction time. It does not eliminate selection bias or training-time missingness effects; the models were not refit on that subset.

One recalled day does not measure usual long-term diet. Day-one collection changed from an in-person interview to telephone collection 3-7 days after the examination. This limits cross-release comparability and immediate screening claims; the study is a retrospective association with current HbA1c, not prospective prediction. Prior prediabetes advice can also affect reported diet, so associations are not causal explanations.

Users may know hypertension/smoking/sitting answers, but nutrient totals require a structured food recall plus nutrient calculation. Planned-meal macros cannot substitute for yesterday's intake. The extension contract supports missing new fields for research, but that alone does not validate an app input workflow.

Primary metrics remain unweighted cohort estimates. The dietary source weights are preserved for audit but not used as predictors. No population-representative dietary estimate is claimed for the imputed full cohort. The full official CDC questionnaire comparison remains unresolved.

## Reproduce and saved files

From the project root, using the Stage 5 Python 3.13 environment:

```powershell
.\.venv-models\Scripts\python.exe src/glucoplan/screening/extended_features.py --download --prepare-only
.\.venv-models\Scripts\python.exe src/glucoplan/screening/extended_features.py
.\.venv-models\Scripts\python.exe -m pytest -q
```

Then run all cells of `04_m1_extended_features.ipynb` to regenerate the paired intervals, plots, recommendation and sensitivity tables. Setup versions are unchanged from `requirements-models.txt`.

Raw files: ignored `data/raw/nhanes_m1_extended/`. Development inputs, source audit, joins, missingness, OOF predictions, fold/pooled metrics, all 75 parameter choices, intervals and recommendation: ignored `data/processed/m1/extended/`. No participant-level data or model environments are committed.

## Validation evidence

- **72 tests passed**, including special-code normalization, cigarette routing, reliable zeros, unreliable recalls, training-only imputation, categorical handling in all five families, predictor allowlists and bootstrap AP equivalence.
- Independent real-data checks confirm unchanged compact values, keys, labels and folds; all 8,732 participants are retained; no test key occurs in the extension data or predictions.
- Every additional source file matches its pinned checksum and required schema; joins are one-to-one and all development participants match each source component.
- New diet values independently match raw reliable-recall records; sitting special codes and hypertension unknown codes are not treated as real values or negative answers.
- All 75 outer-fold records and 15 complete OOF prediction columns are saved. All probabilities are finite and bounded. The notebook executed without cell errors, passed schema validation, and its two plots were visually checked.
- A run/analysis manifest binds code, contract, source snapshot, original split, notebook, environment and result hashes. Original Stage 2 outputs and prior Stage 5 artifact remain unchanged.
