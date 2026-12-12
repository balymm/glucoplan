# Recipe base v1 (W1-T2)

Built on 2026-12-12 with `python -m glucoplan.food_budget.recipe_base`.
Output: `data/processed/recipe_base_v1.json` (git-ignored, stays on the computer).

## Recipes

| Source | Total | Kept | More than 20% rows unresolved | No ingredients |
|---|---|---|---|---|
| povarenok.ru (Русская кухня) | 3707 | 1662 | 2029 | 16 |
| russianfood.com (Казахская кухня) | 195 | 7 | 188 | 0 |
| **All** | **3902** | **1669** | **2217** | **16** |

povarenok.ru collection: list 4307 recipes, parsed 3707, errors 600
(connection reset 584, read timeout 9, page without ingredient block 7). Not yet re-downloaded.

## Ingredient rows (kept recipes)

| Source of the grams | Rows | Share |
|---|---|---|
| stated in the recipe (g) | 5116 | 37.6% |
| converted (ml, cups, spoons, pieces, cloves) | 6381 | 46.9% |
| to taste (0 g) | 860 | 6.3% |
| assumed (one typical piece) | 13 | 0.1% |
| unresolved (grams = null) | 1232 | 9.1% |
| **Total** | **13602** | **100%** |

Most frequent unresolved names: зелень 84, чеснок 75, масло растительное 51,
перец черный 37, ванильный сахар 31, соль 28, ванилин 27, петрушка 22.

## Rules (defaults, not yet confirmed by the team)

- Salt and spices with no amount: "to taste", 0 g, cost 0.
- 1 cup = 225 ml, 1 tbsp = 15 ml, 1 tsp = 5 ml; grams from approximate densities.
- A recipe is kept if at most 20% of its rows are unresolved. Unresolved rows stay with grams = null.
