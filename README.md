# GlucoPlan

Budget-aware, glucose-aware meal planning for people with type 2 diabetes or prediabetes in Almaty.

GlucoPlan builds weekly and monthly meal plans that fit a fixed grocery budget (for example 100,000 ₸ a month) at real Almaty grocery prices from Wolt Market. Each plan is ranked by how much each meal is predicted to raise the person's blood glucose.

> GlucoPlan is a decision-support and education tool, not medical advice. It never recommends medication or insulin doses.

Team: Kospan Kamazhay, Ospanov Dayan, Sekenova Balym (KBTU, 2026).

---

## Architecture

```mermaid
flowchart LR
    subgraph Data
        NH[NHANES]
        CG[CGMacros]
        BI[BIG IDEAs]
        US[USDA FoodData]
        FC[Food.com]
        WM[Wolt Market scraper]
        RB[Recipe base 100-150 recipes]
        LB[Hand-labelled ingredient-product pairs]
    end

    subgraph Modules
        M1[M1 Risk screening<br/>screening/]
        M3[M3 Glucose response<br/>body_response/]
        M2[M2 Response phenotypes<br/>body_response/ stretch]
        M6[M6 Ingredient to product<br/>food_budget/]
        M5[M5 Recipe recommender<br/>food_budget/ stretch]
        M7[M7 Photo to carbs<br/>food_budget/ stretch]
        WF[Energy-balance weight forecast<br/>weight_forecast/]
    end

    OPT[Optimizer: integer linear program<br/>optimizer/]
    API[FastAPI service<br/>api/]

    NH --> M1
    CG --> M3
    BI -->|external test| M3
    US --> RB
    RB --> M6
    WM --> M6
    FC --> M5
    LB --> M6
    CG --> M2

    M3 -->|glucose peak per meal| OPT
    M6 -->|prices, matches| OPT
    M5 -->|accepted recipes| OPT
    OPT --> WF
    WF -->|calorie target adjustment<br/>up to 5 re-runs| OPT
    M1 --> API
    OPT --> API
    API --> OUT[/plan, /risk, /glucose-response, /weight-forecast, /recommend/]
```

### Pipeline

1. Collect and clean data, and build the recipe base with macros per portion.
2. EDA, missing values, scaling, feature engineering.
3. Train and tune each model with cross-validation, and compare each against a simple baseline.
4. Explain M1 and M3 with SHAP.
5. Connect the models through the optimizer and the feedback loop.
6. Serve everything through the API.

### Modules and owners

| Module | What it does | Code | Owner |
|---|---|---|---|
| M1 Risk screening | Predicts prediabetes or diabetes from survey, body measures and diet (NHANES) | `src/glucoplan/screening/` | Ospanov Dayan |
| M3 Glucose response | Predicts post-meal glucose rise and AUC from meal macros and profile | `src/glucoplan/body_response/` | Kospan Kamazhay |
| M2 Response phenotypes | Clusters meals or people by glucose-response shape (stretch) | `src/glucoplan/body_response/` | Kospan Kamazhay |
| Weight forecast | Energy-balance forecast over 8 weeks, plus the calorie feedback loop | `src/glucoplan/weight_forecast/` | Ospanov Dayan |
| M6 Ingredient to product | Matches recipe ingredients (EN and RU) to Wolt Market products | `src/glucoplan/food_budget/` | Sekenova Balym |
| M5 Recommender | Predicts which recipes a user will accept (stretch) | `src/glucoplan/food_budget/` | Sekenova Balym |
| M7 Photo to carbs | Estimates carbs from a meal photo (stretch) | `src/glucoplan/food_budget/` | Sekenova Balym |
| Wolt scraper, recipe base | Daily price table and the recipe base | `src/glucoplan/food_budget/` | Sekenova Balym |
| Optimizer | Picks breakfast, lunch and dinner per day under budget and nutrition rules | `src/glucoplan/optimizer/` | Sekenova Balym |
| API | FastAPI endpoints and the `/plan` route | `src/glucoplan/api/` | shared |

Shared work: the ~200 hand-labelled ingredient ↔ product pairs (about 70 each, labelled in `data/`). Evaluation (RQ1–RQ4) and the system test are shared as well.

---

## Repository layout

```
glucoplan/
├── README.md
├── CODEOWNERS            # who reviews changes in which folder
├── requirements.txt
├── data/
│   ├── raw/              # downloaded public datasets (not committed)
│   └── processed/        # cleaned tables, feature files (not committed)
├── docs/                 # report, slides, decisions log
├── notebooks/
│   ├── kamazhay/         # personal exploration (EDA, experiments)
│   ├── ospanov/
│   └── sekenova/
├── src/glucoplan/
│   ├── screening/        # M1
│   ├── body_response/    # M3, M2
│   ├── food_budget/      # M6, M5, M7, scraper, recipe base
│   ├── optimizer/        # ILP optimizer
│   ├── weight_forecast/  # energy balance and feedback loop
│   └── api/              # FastAPI service
└── tests/
```

## How we work

**Each person works in their own folder.** You own your module folder under `src/glucoplan/` and your notebook folder under `notebooks/`. Experiments go in your notebook folder, and production code goes in your module folder.

**Branches:** one branch per task, named `<owner>/<short-task>`, for example `sekenova/m6-fuzzy-baseline`. Do not commit to `main` directly.

**Pull requests:** every change goes through a PR. The code owner for that folder reviews it (see `CODEOWNERS`). Shared files (`README.md`, `requirements.txt`, `data/` rules, `api/`) need a review from at least one other teammate.

**Data:** only public, de-identified datasets. Raw and processed data are never committed. Do not add personal health data.

**Evaluation rule:** split by person, not by row. Every model is compared with a simple baseline.

**Commits:** short, imperative messages, for example `add fuzzy matcher baseline`.

## Setup

```bash
git clone https://github.com/<ORG_OR_USER>/glucoplan.git
cd glucoplan
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

## Timeline

| Week | Goal |
|---|---|
| 1 | Confirm topic with the instructor. Start the daily Wolt scraper. Download NHANES, CGMacros, BIG IDEAs and USDA. Build the recipe base. EDA and preprocessing. Reproduce the CGMacros baseline. Baselines for M1 and M6. Label ingredient pairs. |
| 2 | Main models, tuning, SHAP. External test on BIG IDEAs. Optimizer v1. Weight-forecast loop. FastAPI and Docker. Stretch models if time allows. |
| 3 | Evaluation (RQ1–RQ4), report, slides, demo rehearsal. |

## Scope

MVP: M1, M3, M6, the optimizer and the weight-forecast loop.
Stretch: M2, M5, M7, and a Streamlit front end for the defence demo.
Future work: type 1 diabetes and children (needs a simulator and stricter safety rules), and a school-cafeteria version.

## Data sources

| Dataset | Used for | Access |
|---|---|---|
| NHANES 2017–2023 | M1 | Open (CDC) |
| CGMacros (45 adults, ~1,700 meals) | M3 training, M2 | Open (PhysioNet, CC BY-NC-SA 4.0) |
| BIG IDEAs Lab (16 adults) | M3 external test | Open (PhysioNet, ODC-By) |
| USDA FoodData Central | Macros per recipe | Open |
| Food.com Recipes and Interactions | M5 | Open (Kaggle) |
| Wolt Market prices (Almaty) | Optimizer cost, M6 | Our daily scraper |
| Recipe base (100–150 recipes) | Plans | Built by us |
| Ingredient ↔ product pairs (~200) | M6 evaluation | Hand-labelled by us |

## References

See `docs/references.md` (to be added).
