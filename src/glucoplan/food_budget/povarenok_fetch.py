"""Collect the Russian cuisine recipes of povarenok.ru (kitchen 101).

Task: [W1-T2] Recipe base, second source. Owner: Sekenova Balym.
Permission: written reply from ООО «МедиаФорт» on 9 December 2026.

Run from the repo root (PowerShell):
    $env:PYTHONPATH="src"
    python -m glucoplan.food_budget.povarenok_fetch               # download, then export
    python -m glucoplan.food_budget.povarenok_fetch --cache-only  # export what is already downloaded, no network

Rules we keep (from the permission and robots.txt):
    - at least 3 seconds after every request, including list pages and 404s;
    - list pages are read as the site's own pagination (~2, ~3, ...); no sort=,
      order=, search, mode=, subcat= or /users/ URLs;
    - only the title and the ingredient list are cached (data/raw/povarenok/,
      git-ignored); only parsed fields go to data/processed/.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import time
from collections.abc import Callable
from pathlib import Path

import requests

from glucoplan.food_budget.povarenok import (
    BASE_URL,
    list_page_url,
    parse_list_html,
    parse_recipe_html,
    trim_recipe_html,
)
from glucoplan.food_budget.recipes_fetch import USER_AGENT, SiteBlockedError, get_html

KITCHEN_ID = 101  # Русская кухня
DELAY_SECONDS = 3.0
MAX_LIST_PAGES = 500  # safety stop; the kitchen lists about 4300 recipes, 15 per page

RAW_DIR = Path("data/raw/povarenok")
PROCESSED_DIR = Path("data/processed")


def recipe_url(rid: str) -> str:
    return f"{BASE_URL}/recipes/show/{rid}/"


RETRY_WAITS = (10, 30, 60)  # seconds before retry 1, 2, 3 after a dropped connection or timeout


def polite_get(session: requests.Session, url: str) -> str | None:
    """GET one page, retrying dropped connections, then wait DELAY_SECONDS whatever the outcome.

    The first full run lost 600 recipes to connection resets with no retry; a reset is retried here.
    A 403 still stops the run (SiteBlockedError is not caught).
    """
    try:
        for attempt in range(len(RETRY_WAITS) + 1):
            try:
                return get_html(session, url)
            except (requests.ConnectionError, requests.Timeout):
                if attempt == len(RETRY_WAITS):
                    raise
                time.sleep(RETRY_WAITS[attempt])
        raise RuntimeError(f"gave up after retries: {url}")  # not reached; keeps the return type honest
    finally:
        time.sleep(DELAY_SECONDS)


def collect_list(fetch_html: Callable[[str], str | None]) -> list[dict]:
    """Read the kitchen list page by page: page 1, then ~2, ~3, ...

    Stops at the first missing page (404), at a page that adds no new recipe
    ids (a repeat or an empty page), or at MAX_LIST_PAGES.
    """
    seen: dict[str, dict] = {}
    pages_read = 0
    for page in range(1, MAX_LIST_PAGES + 1):
        html = fetch_html(list_page_url(page))
        if html is None:
            break
        pages_read += 1
        before = len(seen)
        for record in parse_list_html(html):
            seen.setdefault(record["rid"], record)
        if len(seen) == before:
            break
    print(f"List pages read: {pages_read}")
    return list(seen.values())


def fetch_recipes(session: requests.Session, records: list[dict]) -> tuple[list[dict], list[dict]]:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    recipes: list[dict] = []
    errors: list[dict] = []
    for index, record in enumerate(records, start=1):
        rid = record["rid"]
        cache_path = RAW_DIR / f"{rid}.html"
        try:
            if cache_path.exists():
                html = cache_path.read_text(encoding="utf-8")
            else:
                page = polite_get(session, recipe_url(rid))
                if page is None:
                    errors.append({"rid": rid, "error": "404"})
                    print(f"[{index}/{len(records)}] rid {rid}: 404")
                    continue
                html = trim_recipe_html(page)
                cache_path.write_text(html, encoding="utf-8")
            recipes.append(parse_recipe_html(html, rid=rid, source_url=record["source_url"]))
        except SiteBlockedError:
            raise
        except Exception as exc:
            errors.append({"rid": rid, "error": f"{type(exc).__name__}: {exc}"})
        print(f"[{index}/{len(records)}] rid {rid}: {record['title']}")
    return recipes, errors


def load_cached_recipes(raw_dir: Path = RAW_DIR) -> tuple[list[dict], list[dict]]:
    """Parse every cached recipe page. No network: this exports what was already downloaded."""
    recipes: list[dict] = []
    errors: list[dict] = []
    for cache_path in sorted(raw_dir.glob("*.html")):
        rid = cache_path.stem
        try:
            html = cache_path.read_text(encoding="utf-8")
            recipes.append(parse_recipe_html(html, rid=rid, source_url=recipe_url(rid)))
        except Exception as exc:
            errors.append({"rid": rid, "error": f"{type(exc).__name__}: {exc}"})
    return recipes, errors


def write_output(recipes: list[dict], errors: list[dict]) -> Path:
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    today = dt.date.today().isoformat()
    out_path = PROCESSED_DIR / f"{today}_povarenok_kitchen{KITCHEN_ID}_recipes.json"
    payload = {
        "source": "povarenok.ru",
        "category": f"kitchen {KITCHEN_ID} (Русская)",
        "fetched_on": today,
        "recipe_count": len(recipes),
        "error_count": len(errors),
        "errors": errors,
        "recipes": recipes,
    }
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Saved {len(recipes)} recipes, {len(errors)} errors -> {out_path}")
    return out_path


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Collect povarenok.ru kitchen 101 (Русская кухня).")
    parser.add_argument(
        "--cache-only",
        action="store_true",
        help="Export the pages already saved in data/raw/povarenok; no network, no waiting.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    if args.cache_only:
        recipes, errors = load_cached_recipes()
        print(f"Cached recipe pages found: {len(recipes) + len(errors)}")
        write_output(recipes, errors)
        return

    session = requests.Session()
    session.headers["User-Agent"] = USER_AGENT

    try:
        records = collect_list(lambda url: polite_get(session, url))
    except SiteBlockedError as exc:
        print(f"STOPPED: {exc}")
        print("The site refused access. Nothing was saved. Wait a few hours, then run again.")
        return
    print(f"Unique recipes on the list: {len(records)} (the site header says 4307 for this kitchen)")
    if len(records) < 4000:
        print("WARNING: fewer recipes than expected. A list page may not have parsed; check the page count above.")

    try:
        recipes, errors = fetch_recipes(session, records)
    except SiteBlockedError as exc:
        print(f"STOPPED: {exc}")
        print("Partial cached pages are kept in data/raw/povarenok/ and reused on the next run.")
        return

    write_output(recipes, errors)


if __name__ == "__main__":
    main()
