# Wolt Market API notes

Used by: `src/glucoplan/food_budget/wolt_scraper.py` (task W1-T1).
Status: runs on 2026-12-07 (partial, 345 products) and 2026-12-09 (full scan of slugs 1–300, with pagination). Both runs were done by hand on Windows.

## Endpoint

Found in the browser DevTools (Network → Fetch/XHR) on the store page:

```
GET https://consumer-api.wolt.com/consumer-api/consumer-assortment/v1/venues/slug/{venue}/assortment/categories/slug/{category}?language=ru
```

- `venue`: store slug, for example `wolt-market-shevchenko`.
- `category`: category slug, `menucategory-N`.
- No login needed for reading the catalogue.
- Each response holds up to 50 items. If `metadata.next_page_token` is set, request the next page with `&page_token=<token>`. The token is base64 of a cursor, for example `{"last_num":"4494","page":2}`.

## Category slugs change over time

Slugs are not fixed. The same slug can point to a different category on another day:

| Slug | 7 Dec 2026 | 9 Dec 2026 |
|---|---|---|
| `menucategory-31` | Скидки дня (discounts) | Бананы, Тропические фрукты |
| `menucategory-28` | — | Скидки дня |
| `menucategory-36` | Виноград, Ягоды | Экзотические фрукты |
| `menucategory-33` | — | Виноград, Ягоды |
| `menucategory-88` | Хлеб | Хлебцы |
| `menucategory-85` | — | Хлеб |
| `menucategory-126` | 200 OK, has items | not in the 9 Dec scan |

Consequences:
- Do not hard-code the discount slug. Find it by name.
- Do not use a fixed list of slugs. The scraper scans `menucategory-1` … `-300` on every run and decides by name.
- Compare by name (and `category.id`, which is included in the output), not by slug.
- The 7 Dec run is not comparable with the 9 Dec run category by category.

## Exclusions

Categories are dropped by their exact name (`EXCLUDED_CATEGORY_NAMES` in the scraper). 63 names in total:

- **Service lists:** «Скидки дня», «Скидки», «Новое». Their items also appear in their own categories, so they are dropped to avoid counting items twice. «Скидки» (without «дня») first appeared on 12 Dec 2026 at 18 slugs.
- **Alcohol:** beer, wine, spirits (18 names). Non-alcoholic beer and wine are kept.
- **Household and personal care:** cleaning, paper, laundry, cosmetics, hygiene, stationery, batteries (about 35 names).
- **Baby non-food:** diapers, baby soap, wipes, pacifiers, baby laundry (5 names).
- **Pet food:** «Корм для кошек», «Корм для собак» (2 names).

Kept but questioned: baby food (сухие смеси, каши, детское питание, пюре), «Вода и соки», energy drinks, non-alcoholic beer and wine, «Товары для выпечки». These are kept on purpose.

If a new category appears in the logs that should be excluded, add its exact name to the set.

## Response structure (fields we use)

| Field | Meaning | Example |
|---|---|---|
| `category.id` | Category ID (stored in the output) | `3a69864c591fdf37ffc7e1a1` |
| `category.name` | Category name (Russian) | `Виноград, Ягоды` |
| `items[].id` | Product ID | `189de4402db1df3145f062c4` |
| `items[].name` | Product name | `Голубика 125гр, Китай` |
| `items[].description` | Description (often Kazakh or Russian) | `Көкжидек, 120 г, Қытай` |
| `items[].unit_info` | Pack size | `125 г`, `1 кг` |
| `items[].price` | Price in tiyn (1/100 tenge) | `199000` → 1 990 ₸ |
| `items[].original_price` | Price before discount, tiyn; `null` if none | `58500` → 585 ₸ |
| `items[].unit_price.price` | Price per `unit` (usually per kg), tiyn | `1592000` → 15 920 ₸/kg |
| `items[].unit_price.unit` | Unit for `unit_price` | `kilogram` |
| `items[].barcode_gtin` | EAN barcode | `08872147124244` |
| `items[].purchasable_balance` | Stock count (shown as «Осталось: N») | `6` |
| `items[].sell_by_weight_config` | Set for items sold by weight | `price_per_kg` |
| `items[].dietary_preferences` | Labels such as `halal` | `["halal"]` |
| `items[].restrictions` | Age limits and similar | `age_restricted`, `age_limit: 21` |

## Price units

Checked on three items from the 2026-12-07 responses:
- `price` 199000 for 125 g, `unit_price.price` 1592000 per kg. 199000 / 125 × 1000 = 1 592 000, consistent with tiyn.
- `price` 369900 for 500 g, `unit_price.price` 739800 per kg. Consistent.
- Discount: `original_price` 58500 and `price` 40950 for a 0.45 l energy drink, which is 585 ₸ → 409.5 ₸.

The scraper divides every price by 100. Still to confirm: one item on screen against the CSV.

## Check of category.id (12 Dec 2026)

Page 1 of each kept category from the 9 Dec run was requested again on 12 Dec and compared with the saved raw file.

- 98 category names appear on both days. All 98 have the same `category.id`, so the id is stable for a category.
- Slugs moved: most categories sit one slug higher than on 9 Dec. For example «Яйца» was `menucategory-53` and is now `menucategory-54`. Comparing by slug finds no matches, so compare by name and id.
- A new category «Скидки» appeared at 18 slugs on 12 Dec. It is now excluded by name, like «Скидки дня».

## Not yet verified

- Whether other Almaty Wolt Market stores use the same slugs and category names.
- Terms of use for automated access in Kazakhstan (see Wolt's user terms for KZ).
