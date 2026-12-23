"""Portion counts for recipes, read from the cached recipe pages.

The fetchers keep each page in data/raw/<source>/<rid>.html. The page states the
portion count in its text ("Количество порций: 3" on povarenok), so it is read
from there. No new requests are made to the sites.

    python -m glucoplan.food_budget.servings --folder data/processed --raw data/raw

For each processed recipe file it writes a dated copy with a "servings" field
(None when the page does not state a count), then rebuilds the recipe base as
recipe_base_v2.json.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from bs4 import BeautifulSoup

from glucoplan.food_budget.recipe_base import build_base, source_inputs

PATTERNS = {
    "povarenok": re.compile(r"[Кк]оличество порций[:\s]*(\d+)"),
    "iamcook": re.compile(r"(\d+)\s*порц"),
    "russianfood": re.compile(r"(\d+)\s*порц"),
}
MAX_SERVINGS = 50


def parse_servings(html: str, source: str) -> int | None:
    """Return the portion count stated on the page, or None if the page does not state one."""
    text = re.sub(r"\s+", " ", BeautifulSoup(html, "html.parser").get_text(" "))
    match = PATTERNS[source].search(text)
    if match is None:
        return None
    count = int(match.group(1))
    return count if 1 <= count <= MAX_SERVINGS else None


def enrich(records: list[dict], raw_dir: Path, source: str) -> list[dict]:
    """Add a "servings" field to each record from its cached page."""
    out = []
    for rec in records:
        page = raw_dir / f"{rec['rid']}.html"
        servings = None
        if page.exists():
            servings = parse_servings(page.read_text(encoding="utf-8", errors="ignore"), source)
        out.append({**rec, "servings": servings})
    return out


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Add portion counts from cached pages and rebuild the recipe base.")
    parser.add_argument("--folder", type=Path, default=Path("data/processed"))
    parser.add_argument("--raw", type=Path, default=Path("data/raw"))
    parser.add_argument("--date", default="2026-12-23", help="prefix for the enriched copies")
    args = parser.parse_args(argv)

    for source, path in source_inputs(args.folder):
        doc = json.loads(path.read_text(encoding="utf-8"))
        records = doc["recipes"] if isinstance(doc, dict) else doc
        enriched = enrich(records, args.raw / source, source)
        out = {**doc, "recipes": enriched} if isinstance(doc, dict) else enriched
        new_name = f"{args.date}_{path.name.split('_', 1)[1]}"
        (args.folder / new_name).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
        found = sum(r["servings"] is not None for r in enriched)
        print(f"{source}: {found} of {len(enriched)} pages state a portion count -> {new_name}")

    base = build_base(source_inputs(args.folder))
    base["version"] = "v2"
    out_path = args.folder / "recipe_base_v2.json"
    out_path.write_text(json.dumps(base, ensure_ascii=False, indent=2), encoding="utf-8")
    with_servings = sum(r.get("servings") is not None for r in base["recipes"])
    print(f"recipes in base: {len(base['recipes'])}, with a portion count: {with_servings} -> {out_path}")


if __name__ == "__main__":
    main()
