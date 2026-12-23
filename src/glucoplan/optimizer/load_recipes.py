"""Build optimizer recipes from the recipe base, prices and nutrition.

Inputs (all under data/processed/, git-ignored):
- recipe base JSON from food_budget.recipe_base_v2 (key "recipes", each with "servings");
- prices CSV: columns "ингредиент", "цена_за_г_kzt" (empty = unpriced);
- nutrition CSV: columns "ингредиент", "ккал_100г", "белок_100г", "жир_100г", "углеводы_100г".

Rules
- grams of a row = mean of grams_min and grams_max; rows with no grams are skipped.
- rows with source "to_taste" or "unresolved" are skipped (salt and spices with no amount).
- basis "dish": a row heavier than MAX_ROW_G, or a dish heavier than MAX_DISH_G, is rejected.
- basis "portion": a recipe with more than MAX_PORTION_G grams per portion is rejected. A batch for
  many portions can have a 3 kg row, so the size limit applies per portion, not per row.
- at least MIN_SHARE of the grams need a price, and at least MIN_SHARE need nutrition data.
- basis "portion" (default): cost and nutrition are divided by the portion count stated on the
  page. A recipe without a portion count is rejected, because its numbers cannot be put per portion.
- basis "dish": cost and nutrition are for the whole dish, as before.
- after the division, a portion under MIN_KCAL is rejected (a garnish or a drink).

Run:
    python -m glucoplan.optimizer.load_recipes \
        --recipe-base data/processed/recipe_base_v2.json \
        --prices data/processed/ingredient_prices_top60_2026-12-23.csv \
        --nutrition data/processed/nutrition_top60_2026-12-23.csv \
        --out data/processed/recipes_for_optimizer_portion_2026-12-23.json
"""

from __future__ import annotations

import argparse
import csv
import json
import statistics
from pathlib import Path

MIN_SHARE = 0.8
MAX_ROW_G = 2000.0
MAX_DISH_G = 5000.0
MAX_PORTION_G = 1500.0
MIN_KCAL = 100.0
SKIP_SOURCES = frozenset({"to_taste", "unresolved"})
BASES = ("portion", "dish")


def load_prices(path: Path) -> dict[str, float]:
    """Ingredient -> KZT per gram. Rows with an empty price are left out (unpriced)."""
    with path.open(encoding="utf-8", newline="") as fh:
        return {r["ингредиент"]: float(r["цена_за_г_kzt"])
                for r in csv.DictReader(fh) if r["цена_за_г_kzt"].strip()}


def load_nutrition(path: Path) -> dict[str, dict[str, float]]:
    """Ingredient -> kcal, protein, fat, carbs per 100 g."""
    with path.open(encoding="utf-8", newline="") as fh:
        return {r["ингредиент"]: {
            "kcal": float(r["ккал_100г"]),
            "protein": float(r["белок_100г"]),
            "fat": float(r["жир_100г"]),
            "carbs": float(r["углеводы_100г"]),
        } for r in csv.DictReader(fh)}


def _grams(row: dict) -> float:
    values = [v for v in (row.get("grams_min"), row.get("grams_max")) if v is not None]
    return statistics.mean(values) if values else 0.0


def build_recipes(recipe_base: list[dict], prices: dict[str, float],
                  nutrition: dict[str, dict[str, float]],
                  basis: str = "portion") -> tuple[list[dict], dict[str, int]]:
    """Return (kept recipes as optimizer-ready dicts, count of rejected recipes per reason)."""
    if basis not in BASES:
        raise ValueError(f"basis must be one of {BASES}, got {basis!r}")
    kept: list[dict] = []
    rejected = {"no_servings": 0, "no_grams": 0, "row_too_heavy": 0, "dish_too_heavy": 0, "portion_too_heavy": 0,
                "price_share": 0, "nutrition_share": 0, "kcal_too_low": 0}

    for rec in recipe_base:
        servings = rec.get("servings")
        if basis == "portion" and servings is None:
            rejected["no_servings"] += 1
            continue
        divisor = servings if basis == "portion" else 1

        total_g = priced_g = nutr_g = 0.0
        cost = kcal = protein = fat = carbs = 0.0
        too_heavy = False

        for row in rec["ingredients"]:
            if row["source"] in SKIP_SOURCES:
                continue
            grams = _grams(row)
            if grams <= 0:
                continue
            if basis == "dish" and grams > MAX_ROW_G:
                too_heavy = True
            total_g += grams
            name = row["name"]
            if name in prices:
                priced_g += grams
                cost += grams * prices[name]
            if name in nutrition:
                nutr_g += grams
                n = nutrition[name]
                kcal += grams / 100 * n["kcal"]
                protein += grams / 100 * n["protein"]
                fat += grams / 100 * n["fat"]
                carbs += grams / 100 * n["carbs"]

        if total_g == 0:
            rejected["no_grams"] += 1
        elif basis == "dish" and too_heavy:
            rejected["row_too_heavy"] += 1
        elif basis == "dish" and total_g > MAX_DISH_G:
            rejected["dish_too_heavy"] += 1
        elif basis == "portion" and total_g / servings > MAX_PORTION_G:
            rejected["portion_too_heavy"] += 1
        elif priced_g / total_g < MIN_SHARE:
            rejected["price_share"] += 1
        elif nutr_g / total_g < MIN_SHARE:
            rejected["nutrition_share"] += 1
        elif kcal / divisor < MIN_KCAL:
            rejected["kcal_too_low"] += 1
        else:
            kept.append({
                "recipe_id": rec["id"], "name": rec["title"],
                "kcal": round(kcal / divisor, 1), "protein_g": round(protein / divisor, 1),
                "fat_g": round(fat / divisor, 1), "carbs_g": round(carbs / divisor, 1),
                "cost_kzt": round(cost / divisor, 1), "accepted": True,
                "source_url": rec["source_url"],
                "servings": servings, "basis": basis,
                "price_share": round(priced_g / total_g, 3),
                "nutrition_share": round(nutr_g / total_g, 3),
            })
    return kept, rejected


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build optimizer recipes per portion (default) or per dish.")
    parser.add_argument("--recipe-base", type=Path, required=True)
    parser.add_argument("--prices", type=Path, required=True)
    parser.add_argument("--nutrition", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--basis", choices=BASES, default="portion")
    args = parser.parse_args(argv)

    base = json.loads(args.recipe_base.read_text(encoding="utf-8"))["recipes"]
    kept, rejected = build_recipes(base, load_prices(args.prices), load_nutrition(args.nutrition), args.basis)
    args.out.write_text(json.dumps(kept, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"basis": args.basis, "base": len(base), "kept": len(kept), "rejected": rejected},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
