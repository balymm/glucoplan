# Data collection: Wolt Market prices

Task: W1-T1. Code: `src/glucoplan/food_budget/wolt_scraper.py`. API details: `docs/wolt-api.md`.

## Why we collect it

The optimizer needs real prices for the budget constraint, and M6 needs real product names and EAN barcodes to match recipe ingredients to products. Prices change, so we take a snapshot every day.

## How it works, step by step

1. **Scan slugs.** The scraper requests `menucategory-1` … `-300` one by one, with a pause of 1.5 seconds between requests. Empty or missing slugs are skipped. A full run takes about 10 minutes.
2. **Read every page.** A category can have several pages of 50 items. The scraper follows `next_page_token` until it is `null`.
3. **Decide by name.** Each category has a name and an ID. Categories whose name is in `EXCLUDED_CATEGORY_NAMES` are recorded but not kept. Categories are never matched by slug, because slugs change (see `docs/wolt-api.md`).
4. **Save raw data.** Every page of every kept category is saved as it came from the API, in `data/raw/<date>/`. Raw files are never edited. If the parsing changes later, the raw files can be parsed again.
5. **Parse to a table.** Each product becomes one row: name, description, pack size, price in tenge, price per kg, EAN, stock, discount, delivery options and more (27 columns, see `CSV_FIELDS`).
6. **Remove duplicates.** The same product can appear in two kept categories. The first occurrence is kept, and the count is written to the output as `duplicates_removed`.
7. **Write the outputs.** Three files per day in `data/processed/`:
   - `<date>_wolt-market-shevchenko.csv`: flat table for analysis and M6.
   - `<date>_wolt-market-shevchenko.json`: the same products, plus a summary of kept and excluded categories, empty slugs and the duplicate count.
   - Raw pages in `data/raw/<date>/` (not committed to git).

## What counts as food

Kept: fruits, vegetables, dairy, eggs, meat, poultry, fish, sausages, cereals, pasta, canned goods, spices and oils, bread, frozen food, sweets and snacks, water, juices, soft drinks, tea and coffee, ice cream, ready meals.

Excluded by name: service lists, alcohol, household goods, personal hygiene, baby non-food items and pet food.

Kept on purpose, even though they are not typical diabetic food: baby food, sugary drinks, energy drinks, non-alcoholic beer and wine, baking goods.

## Limits and risks

- **Slugs change.** A run can only be compared with another run by category name and ID, not by slug.
- **Excluded names are exact.** A new category with a different spelling will not be excluded. Check the excluded list in the summary after each run.
- **Discounts.** Discount prices are in `original_price_kzt` and `price_kzt`. The discount list itself is excluded, because its items already appear in their own categories.
- **Stock is a snapshot.** `purchasable_balance` shows stock at the moment of the run only.
- **Single store.** The scraper covers only Wolt Market Shevchenko in Almaty. Other stores need a separate run.
- **Terms of use.** Check Wolt's terms for Kazakhstan before running this on a schedule. This has not been verified yet.

## How to run

From the repo root:

```
python src/glucoplan/food_budget/wolt_scraper.py
```

Expected end of the log:

```
Kept categories: N. Excluded: M. Empty slugs: K. Duplicates removed: D.
Wrote P products to ... .csv and ... .json
```

## Status

- 2026-12-07: first run, partial (345 products), before pagination and full slug scan.
- 2026-12-09: discovery scan of slugs 1–300 (194 categories with items).
- 2026-12-09: full run with the name filter, slugs 1–300: kept 132 categories, excluded 62 by name, 106 empty slugs, 0 duplicates; 2465 products written to CSV and JSON.
- Price check done: one item (Авокадо Израиль, 180 g) shows 995 KZT on the site, same as the CSV.
- Open: category.id stability on the next run.
- Open: confirm one price on screen against the CSV; confirm `category.id` stays stable across days.
