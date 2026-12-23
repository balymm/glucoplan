"""Build the W1-T2 recipe base: ingredient amounts in grams.

Task: [W1-T2] Recipe base (100-150 recipes with grams). Owner: Sekenova Balym.

Input: processed JSON from the russianfood (Kazakh), povarenok (Russian) and iamcook (Kazakh section) collectors.
The iamcook file is optional; it is used when it exists in the folder.
Output: data/processed/recipe_base_v1.json (git-ignored, stays on the computer).

Rules (defaults, to be confirmed by the team):
    stated     amount given in g: used as is
    converted  ml, cup (225 ml), tbsp (15 ml), tsp (5 ml), pcs, clove: converted with
               approximate tables below
    to_taste   salt and spices with no amount: 0 g, cost 0
    assumed    typical onion, egg, chicken fillet with no amount: one typical piece
    unresolved anything else (unknown density or piece weight, raw units, no amount).
               A recipe is kept only if at most MAX_UNRESOLVED_SHARE of its rows are
               unresolved. Unresolved rows stay in the recipe with grams = null, so the
               optimizer can skip them.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

CUP_ML = 225.0  # the site defines стакан = 225 мл
TBSP_ML = 15.0
TSP_ML = 5.0
CLOVE_G = 5.0
MAX_UNRESOLVED_SHARE = 0.20

# Approximate grams per millilitre. Keys are substrings of the lowercase name; the first match wins.
DENSITY_G_PER_ML = [
    ("масло сливочное", 1.0),
    ("масло", 0.92),
    ("мука", 0.58),
    ("сахар", 0.89),
    ("соль", 1.2),
    ("крахмал", 0.53),
    ("какао", 0.45),
    ("мед", 1.4),
    ("сметана", 1.0),
    ("майонез", 0.96),
    ("сода", 1.0),
    ("разрыхлитель", 0.8),
    ("дрожжи", 0.6),
    ("манн", 0.7),
    ("сливки", 1.0),
    ("молоко", 1.03),
    ("кефир", 1.03),
    ("простокваш", 1.03),
    ("вода", 1.0),
    ("уксус", 1.0),
]

# Typical weight of one piece in grams. Keys are substrings of the lowercase name.
PIECE_GRAMS = [
    ("перец болгарский", 150.0),
    ("яйцо", 50.0),
    ("лук", 100.0),
    ("морковь", 100.0),
    ("картофель", 100.0),
    ("помидор", 120.0),
    ("огурец", 100.0),
    ("лимон", 100.0),
    ("яблоко", 150.0),
    ("филе", 150.0),
    ("лавровый", 0.3),
    ("душистый", 0.2),
    ("чеснок", 5.0),
    ("желток", 18.0),
    ("ванильный сахар", 10.0),
]

# Used only when the row has no amount at all.
ASSUMED_PIECE_GRAMS = [
    ("лук репчатый", 100.0),
    ("яйцо", 50.0),
    ("куриное филе", 150.0),
    ("курица отварная", 150.0),
]

TO_TASTE_KEYS = (
    "соль",
    "перец черный",
    "перец молотый",
    "ванилин",
    "корица",
    "специи",
    "приправа",
    "лавровый",
    "гвоздика",
    "мускатн",
    "кориандр",
    "тмин",
    "паприка",
    "куркума",
    "карри",
)


def _lookup(table, name, default=None):
    for key, value in table:
        if key in name:
            return value
    return default


def _is_to_taste(name: str) -> bool:
    return any(key in name for key in TO_TASTE_KEYS)


def convert_row(row: dict) -> dict:
    """Return one ingredient with grams_min, grams_max and the source of the number."""
    name = row["name"]
    lower = name.lower().replace("ё", "е")
    out = {"name": name, "raw": row.get("raw"), "grams_min": None, "grams_max": None, "source": "unresolved"}
    low, high, unit = row.get("amount_min"), row.get("amount_max"), row.get("unit")

    if low is None:
        if _is_to_taste(lower):
            out.update(grams_min=0.0, grams_max=0.0, source="to_taste")
            return out
        piece = _lookup(ASSUMED_PIECE_GRAMS, lower)
        if piece is not None:
            out.update(grams_min=piece, grams_max=piece, source="assumed")
        return out

    if high is None:
        high = low
    factor = None
    stated = False
    if unit == "g":
        factor, stated = 1.0, True
    elif unit == "ml":
        factor = _lookup(DENSITY_G_PER_ML, lower, default=1.0)  # liquids default to water
    elif unit in ("cup", "tbsp", "tsp"):
        density = _lookup(DENSITY_G_PER_ML, lower)
        if density is not None:
            factor = {"cup": CUP_ML, "tbsp": TBSP_ML, "tsp": TSP_ML}[unit] * density
    elif unit == "pcs":
        factor = _lookup(PIECE_GRAMS, lower)
    elif unit == "clove":
        factor = CLOVE_G

    if factor is None:
        return out
    out.update(
        grams_min=round(low * factor, 1),
        grams_max=round(high * factor, 1),
        source="stated" if stated else "converted",
    )
    return out


def build_recipe(recipe: dict, source: str) -> tuple[dict | None, str]:
    """Return (recipe or None, reason). None means the recipe is dropped."""
    rows = [convert_row(item) for item in recipe.get("ingredients", [])]
    if not rows:
        return None, "no_ingredients"
    share = sum(row["source"] == "unresolved" for row in rows) / len(rows)
    if share > MAX_UNRESOLVED_SHARE:
        return None, "too_many_unresolved"
    built = {
        "id": f"{source}:{recipe['rid']}",
        "title": recipe.get("title", ""),
        "source": source,
        "source_url": recipe.get("source_url"),
        "servings": recipe.get("servings"),
        "unresolved_share": round(share, 3),
        "ingredients": rows,
    }
    return built, "kept"


def load_recipes(path: Path) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))["recipes"]


def build_base(inputs: list[tuple[str, Path]]) -> dict:
    recipes: list[dict] = []
    counts: dict[str, dict[str, int]] = {}
    row_sources: dict[str, int] = {}
    for source, path in inputs:
        source_counts = {"total": 0, "kept": 0, "too_many_unresolved": 0, "no_ingredients": 0}
        for raw_recipe in load_recipes(path):
            source_counts["total"] += 1
            built, reason = build_recipe(raw_recipe, source)
            source_counts[reason] = source_counts.get(reason, 0) + 1
            if built is None:
                continue
            recipes.append(built)
            for row in built["ingredients"]:
                row_sources[row["source"]] = row_sources.get(row["source"], 0) + 1
        counts[source] = source_counts
    return {
        "version": "v1",
        "rules": {
            "max_unresolved_share": MAX_UNRESOLVED_SHARE,
            "cup_ml": CUP_ML,
            "tbsp_ml": TBSP_ML,
            "tsp_ml": TSP_ML,
            "clove_g": CLOVE_G,
            "densities_are_approximate": True,
        },
        "counts": counts,
        "row_sources_in_kept_recipes": row_sources,
        "recipes": recipes,
    }


def latest(pattern: str, folder: Path) -> Path:
    matches = sorted(folder.glob(pattern))
    if not matches:
        raise FileNotFoundError(f"No file matching {pattern} in {folder}")
    return matches[-1]


def source_inputs(folder: Path) -> list[tuple[str, Path]]:
    """Latest processed file per source. The iamcook section is optional: used only if it was collected."""
    inputs = [
        ("russianfood", latest("*russianfood*_recipes.json", folder)),
        ("povarenok", latest("*povarenok_kitchen101_recipes.json", folder)),
    ]
    iamcook = sorted(folder.glob("*iamcook*_recipes.json"))
    if iamcook:
        inputs.append(("iamcook", iamcook[-1]))
    return inputs


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Build the W1-T2 recipe base in grams.")
    parser.add_argument("--folder", type=Path, default=Path("data/processed"))
    args = parser.parse_args(argv)
    base = build_base(source_inputs(args.folder))
    out_path = args.folder / "recipe_base_v1.json"
    out_path.write_text(json.dumps(base, ensure_ascii=False, indent=2), encoding="utf-8")
    for source, values in base["counts"].items():
        print(f"{source}: {values}")
    print(f"row sources in kept recipes: {base['row_sources_in_kept_recipes']}")
    print(f"Saved {len(base['recipes'])} recipes -> {out_path}")


if __name__ == "__main__":
    main()
