# Task tracker

Naming: branch `w<week>t<n>-<short-name>`, commit prefix `[W<week>-T<n>]`.
Status: `todo`, `in progress`, `done`, `blocked`.

## Week 1

| Task | Title | Owner | Status | Commits / PRs | Notes |
|---|---|---|---|---|---|
| W1-T1 | Wolt scraper (Wolt Market, Shevchenko, Almaty) | Sekenova Balym | done | `[W1-T1] Add Wolt Market scraper...` | 2026-12-09 full run over slugs 1–300: 2465 products from 132 kept categories; 62 excluded by name; 106 empty slugs; 0 duplicates. Outputs: raw JSON per page, flat CSV (27 columns, incl. discounts and EAN), and a daily JSON with a category summary. Price checked on 2026-12-09: item 49f6b8a519da459bd9ade8dd (Авокадо Израиль, 180 g) shows 995 KZT on the site, same as CSV. category.id checked on 2026-12-12: stable by name (98 of 98 names on both days). «Скидки» added to exclusions on 12 Dec; see `docs/wolt-api.md`. |
| W1-T2 | Recipe base (100–150 recipes with grams) | Sekenova Balym | done | `[W1-T2] Add povarenok kitchen 101 collector with retries`, `[W1-T2] Add iamcook Kazakhstan source and recipe base sources` | Start with plov, manty, lagman. Built 12 Dec: 1916 recipes kept (povarenok 1888, iamcook 21, russianfood 7) out of 4531 parsed. See `docs/recipe-base-v1.md`. |
| W1-T3 | Hand-label ingredient ↔ product pairs (~200 total, ~70 each) | All three | done | | Shared evaluation set for M6 |
| W1-T4 | M6 baseline (fuzzy match, Accuracy@1 and @5) | Sekenova Balym | done | | Run 12 Dec: 210 labelled pairs (labels sheet rev 169) vs snapshot 2026-12-09 (2465 products, 71 of 105 ingredients with a label-1 product). Accuracy@1 0.718 (51/71), Accuracy@5 0.803 (57/71). Labels agreed with the team; metric not yet agreed. Depends on W1-T1 and W1-T3 |
| W1-T5 | Start M3 reproduction on CGMacros | Kospan Kamazhay | done | `[W1-T5] Add M3 CGMacros baseline...`, `[W2-T2] Run M3 on real CGMacros...` | Real run 23 Dec: 1,659 meals, 45 people, LOPO. XGBoost iAUC r 0.588 (authors ≈ 0.64), rise r 0.639. Plan-time model (meal+time+person) r 0.531 → `models/m3_iauc_libre.joblib`. See `src/glucoplan/body_response/README.md`. |
| W1-T6 | Start M1 baseline on NHANES (CDC score vs. Logistic Regression) | Ospanov Dayan | done | `[W1-T6] Add NHANES screening baselines` | Implemented Logistic Regression and reduced CDC-inspired score; full CDC comparison remains unavailable across releases. Development OOF AP 0.517, ROC-AUC 0.722. See `notebooks/dayan/M1_STAGE4_REPORT.md`. Final 13-input model on the locked test: AP 0.546, ROC-AUC 0.743; see `notebooks/dayan/M1_FINAL_REPORT.md`. |
| W1-T7 | Download NHANES, CGMacros, BIG IDEAs, USDA | All three | in progress | | Raw data goes to `data/raw/`, never committed |

## Week 2

| Task | Title | Owner | Status | Notes |
|---|---|---|---|---|
| W2-T1 | Optimizer v1 (PuLP) | Sekenova Balym | in progress | Needs M3 and M6 outputs. M6 ready: data/processed/recipes_for_optimizer_2026-12-23.json. M3 hand-off: fill_glucose_peaks |
| W2-T2 | External test of M3 on BIG IDEAs | Kospan Kamazhay | done | BIG IDEAs v1.1.2, 12 people, 540 meals, Dexcom, shared features: iAUC r 0.27 (vs 0.55 inside CGMacros), within-person r 0.46. Absolute level does not transfer; ranking within a person partly does. |
| W2-T3 | Weight forecast and feedback loop | Ospanov Dayan | done | [56-day projection, optimizer feedback and API checks](../src/glucoplan/weight_forecast/README.md) |
| W2-T4 | FastAPI + Docker | Shared | todo | |
| W2-T5 | Stretch: M5 recommender | Sekenova Balym | todo | Only if MVP is done |
| W2-T6 | Stretch: M7 photo → carbs | Sekenova Balym | todo | Only if MVP is done |

## Week 3

| Task | Title | Owner | Status | Notes |
|---|---|---|---|---|
| W3-T1 | Evaluation RQ1–RQ4 | Shared | todo | |
| W3-T2 | Report and slides | Kospan Kamazhay (report), all (slides) | todo | |
| W3-T3 | Demo rehearsal | All three | todo | |
