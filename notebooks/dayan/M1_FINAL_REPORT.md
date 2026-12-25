# M1 final completion report

Owner: Ospanov Dayan

Completed: 8 December 2026

M1's local research implementation now includes frozen compact/extended models, development explanations/error review, final reserved-test evaluation, a validated `/risk` endpoint and Docker configuration. It remains a research prototype with significant subgroup limitations, not a clinically validated service.

## Final candidate and chronology

The user authorized finalizing **13-feature Logistic Regression**, with compact Logistic Regression as a prespecified practical comparison. This explicit choice supersedes the extension's provisional fewer-feature Random Forest recommendation. No additional model family or feature was selected after test access.

1. Checked raw versus sigmoid-calibrated predictions using development participants only. Calibration fits and C tuning stayed inside the outer training data.
2. Chose sigmoid for each candidate under the saved Brier/AP rule. Improvements were very small; log loss did not uniformly improve.
3. Fitted the two recipes on all 8,732 development participants, removed training search objects from deployable pipelines, and saved checksums, feature order, thresholds and range metadata in immutable `freeze.json`.
4. Reviewed development false positives/negatives and subgroups, and generated SHAP explanations of the final probability output. The age imbalance in recall was visible before test access.
5. Validated API behavior with synthetic requests and ran the full test suite.
6. Opened the reserved test set once, generated predictions for both frozen candidates, and recorded their checksum in the test-access ledger. Subsequent analysis reads cached predictions only; no tuning or refitting follows.

The models were fixed before test labels influenced evaluation. Source-integrity summaries had already seen aggregate labels during Stage 2; this was disclosed in the protocol and does not constitute a claim that nobody had ever viewed the cohort's label counts.

The immutable freeze checksum is:

```text
98327b76a9dcbd0e8d3a55b70929bff9f5f5bcbbe4834bbfc8df0a8aa7ce7b1d
```

The cached test-prediction checksum is:

```text
da56e901749b581613875afa09a85b231b92f56b8904b83210fc91854c7ec80f
```

The freeze's `test_evaluated=false` records its pre-access state; the separate completed test ledger is the authority for current access status. Do not edit the freeze to update that historical flag.

## Reserved test results

2,183 participants: 725 positive HbA1c labels and 1,458 negative. All metrics are unweighted selected-cohort estimates.

| Variant | AP | ROC-AUC | Recall | Precision | Specificity | Brier |
|---|---|---|---|---|---|---|
| extended | 0.5460 | 0.7429 | 81.24% | 47.50% | 55.35% | 0.1878 |
| compact | 0.5156 | 0.7269 | 81.93% | 46.52% | 53.16% | 0.1928 |

Extended threshold is 0.27535274263910625; compact is 0.273330825101543. Both were chosen before test access. Extended confusion counts are TP 589, FN 136, TN 807 and FP 651. More than half of its positive screens are false positives.

Conditional 95% intervals for extended: recall **78.1-84.0%**, precision **45.6-49.2%**, AP **0.514-0.582**, ROC-AUC **0.720-0.763**. Its paired AP gain over compact is about 0.0304, with conditional interval **0.0169-0.0454**. The intervals use 1,000 paired participant bootstraps stratified by release/label; they exclude selection/tuning and complex-survey uncertainty. The recall interval includes values below the 80% development target.

The prespecified fixed-0.5 comparison is also saved; extended recall falls to 37.5% and precision rises to 56.4%. We did not use these results to pick a new cutoff.

## Important limitations found

- **Age 20-39 test recall is 26.0%** (96 positive labels among 682 participants), so most positive young adults are missed. Recall is 78.7% at ages 40-59 and 97.5% at 60+. Older-adult specificity is only 8.3%, so almost all older adults screen positive. No subgroup-specific cutoff was tuned.
- Release-level precision differs (about 52.3% earlier versus 41.8% newer). Overall metrics do not establish performance in a new cohort or in Almaty.
- Dietary recall is one noisy day and collection timing/mode changed between releases. Unknown/imputed dietary inputs, complete-case core selection and prior prediabetes advice limit interpretation.
- HbA1c is a survey research label, not a confirmed clinical diagnosis. Medication and pregnancy exclusions are limited by public questionnaire/reporting rules. Diabetes type is not established.
- The official full CDC comparison remains unresolved because required items are unavailable across releases.

These findings constrain use even though the aggregate recall point estimate exceeds the development target. Future improvements need a new model version and an independent evaluation strategy; this reserved test set is now consumed.

## Explanations and reproducible artifacts

[05_m1_final.ipynb](05_m1_final.ipynb) is fully executed. It reads cached test predictions and shows calibration tables, development subgroups, final probability SHAP, bootstrap/paired intervals, final test subgroups, bin-count reliability tables and a compact-only descriptive survey-weight sensitivity check. It does not call model prediction on test data.

Permutation SHAP uses 40 sampled development profiles, 20 development background profiles and three permutation cycles. Local probability additivity was checked to 1e-6. Calories, carbohydrates, age and fat have the largest average absolute attributions in this small sample. Strongly correlated energy/macros and independent masking can create unrealistic combinations, so explanations are not causal or dietary recommendations.

Ignored `data/processed/m1/final/` contains both portable artifacts, immutable freeze, development OOF and calibration data, error/SHAP audits, cached test predictions, access ledger, test metrics/intervals, subgroups and reliability outputs. The run manifest records environment, artifact/source/code hashes and validation evidence. Do not commit participant-level files or model binaries.

## API implementation and demo

Reusable prediction is in [risk.py](../../src/glucoplan/screening/risk.py); FastAPI entrypoint is [api/main.py](../../src/glucoplan/api/main.py). Inputs are validated for numeric types/units, core completeness, eligibility, categories and diet consistency. Invalid/ineligible requests return 422 without a score; unavailable/corrupt artifacts return 503. Validation errors omit submitted input values. Model checksums are verified before loading.

Auto mode uses compact when all nine extra inputs are absent, otherwise extended. Explicit variants are supported. The response identifies its variant, frozen threshold, calibration, missing inputs and development-range warnings, and states that this is a research estimate with age-group and population limitations. No medication/insulin advice or request-body persistence is implemented.

A fully synthetic [example request](../../examples/m1_risk_request.json) was successfully submitted through the API and matched direct inference. It is not a real health record or dietary recommendation. [API README](../../src/glucoplan/api/README.md) gives the run command:

```powershell
.\.venv-models\Scripts\python.exe -m uvicorn glucoplan.api.main:app --app-dir src --host 127.0.0.1 --port 8000
```

Dockerfile and localhost-only compose configuration mount artifacts read-only and use minimal pinned API requirements. **Docker image build and local startup are now verified.** Live HTTP checks passed for health, docs, schema, both model variants and four invalid/ineligible request cases. Container probabilities matched local inference to 1e-12, and inspection confirmed the model mount is read-only. The validation record is saved in ignored `data/processed/m1/final/docker_validation.json`. Local FastAPI integration and model loading without boosting, SMOTE or SHAP libraries were verified; the prediction artifacts depend only on sklearn preprocessing/calibration and its numeric runtime.

## Reproduction and access guard

Install pinned final tooling into the Python 3.13 environment, then from the repository root:

```powershell
uv pip install --python .venv-models/Scripts/python.exe -r src/glucoplan/screening/requirements-final.txt
.\.venv-models\Scripts\python.exe -m src.glucoplan.screening.finalize_m1 prepare
.\.venv-models\Scripts\python.exe -m src.glucoplan.screening.finalize_m1 explain
.\.venv-models\Scripts\python.exe -m src.glucoplan.screening.finalize_m1 evaluate
.\.venv-models\Scripts\python.exe -m pytest -q
```

`prepare` verifies an existing freeze rather than refitting. `evaluate` uses cached predictions when the ledger exists and rejects changed frozen recipes or cached data. On a genuinely fresh reproduction, these commands require the previously prepared Stage 2/3/extended snapshots and Stage 5 extension OOF predictions. The report notebook then regenerates analyses from cached predictions. Do not delete the ledger to retune/reopen the final test set.

## Validation and remaining integration work

**95 tests pass** in the model environment, including request/eligibility rules, finite/type checks, all-or-none reliable diet inputs, dtype/serialization parity, range warnings, model corruption, cache reuse without test-feature access and changed-freeze rejection. The final notebook passed schema validation and executed without cell errors. Two figures were visually inspected.

The local research implementation is complete. Shared API changes need teammate review before merge. External clinical/local-population validation, the full CDC comparison, and other project modules remain outside what was completed here. The API is running locally in Docker; no commit, push, remote publication or production deployment was performed.
