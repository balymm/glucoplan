"""Load the Wolt Market catalogue snapshot for the M6 matcher.

Reads the `products` list written by wolt_scraper. Excluded categories are not in that list.
The product name is the `name` field (for example "Лимон 2шт"), not `description`.
"""

import json


def load_catalogue(path: str) -> list[tuple[str, str]]:
    """Return (item_id, name) for every product in a Wolt snapshot JSON file."""
    with open(path, encoding="utf-8") as fh:
        snapshot = json.load(fh)

    catalogue: list[tuple[str, str]] = []
    seen: set[str] = set()
    for item in snapshot["products"]:
        item_id = item["item_id"]
        if item_id in seen:
            raise ValueError(f"duplicate item_id in snapshot: {item_id}")
        seen.add(item_id)
        catalogue.append((item_id, item["name"]))
    return catalogue
