# Recipe base v1 (W1-T2)

Built on 2026-12-12 with `python -m glucoplan.food_budget.recipe_base`.
Output: `data/processed/recipe_base_v1.json` (git-ignored, stays on the computer).

## Recipes

| Source | Total | Kept | More than 20% rows unresolved | No ingredients |
|---|---|---|---|---|
| povarenok.ru (Русская кухня) | 4299 | 1888 | 2394 | 17 |
| russianfood.com (Казахская кухня) | 195 | 7 | 188 | 0 |
| iamcook.ru (Казахстан) | 37 | 21 | 16 | 0 |
| **All** | **4531** | **1916** | **2598** | **17** |

povarenok.ru collection: list 4307 recipes, parsed 4299 (re-download on 12 Dec with retries for connection errors).
iamcook.ru collection: 37 recipes, 0 errors, collected under the site admin's written permission (12 Dec).

## Ingredient rows (kept recipes)

| Source of the grams | Rows | Share |
|---|---|---|
| stated in the recipe (g) | 5862 | 37.4% |
| converted (ml, cups, spoons, pieces, cloves) | 7357 | 46.9% |
| to taste (0 g) | 1012 | 6.5% |
| assumed (one typical piece) | 13 | 0.1% |
| unresolved (grams = null) | 1432 | 9.1% |
| **Total** | **15676** | **100%** |

## Rules (defaults, not yet confirmed by the team)

- Salt and spices with no amount: "to taste", 0 g, cost 0.
- 1 cup = 225 ml, 1 tbsp = 15 ml, 1 tsp = 5 ml; grams from approximate densities.
- A recipe is kept if at most 20% of its rows are unresolved. Unresolved rows stay with grams = null.
