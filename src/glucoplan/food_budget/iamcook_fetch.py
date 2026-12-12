"""Collect the Kazakh cuisine section of iamcook.ru (раздел «Казахстан»).

Task: [W1-T2] Recipe base, third source. Owner: Sekenova Balym.
Permission: written reply from the administration of iamcook.ru on 12 December 2026.

Run from the repo root (PowerShell):
    $env:PYTHONPATH="src"
    python -m glucoplan.food_budget.iamcook_fetch               # download, then export
    python -m glucoplan.food_budget.iamcook_fetch --cache-only  # export what is already downloaded, no network

Rules we keep (from the permission):
    - at least 3 seconds after every request, including the section page and errors;
    - no photos, cooking steps, comments, descriptions, ratings or author names;
    - source_url (a link back to iamcook.ru) is kept with every recipe;
    - only the trimmed HTML (title and ingredient list) is cached, in data/raw/iamcook/
      (git-ignored); only parsed fields go to data/processed/;
    - on a 403 the run stops at once; nothing is retried around it.

Connection drops are retried with waits (10, 30, 60 seconds), because the earlier
povarenok run lost 600 recipes to connection resets without retries.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import time
from collections.abc import Callable
from pathlib import Path

import requests

from glucoplan.food_budget.iamcook import (
    parse_recipe_html,
    parse_section_html,
    recipe_url,
    section_url,
    trim_recipe_html,
)
from glucoplan.food_budget.recipes_fetch import USER_AGENT, SiteBlockedError

DELAY_SECONDS = 3.0
TIMEOUT_SECONDS = 20
RETRY_WAITS = (10, 30, 60)  # seconds to wait before retry 1, 2, 3 on connection errors, 429 and 5xx

RAW_DIR = Path("data/raw/iamcook")
PROCESSED_DIR = Path("data/processed")


def get_page(session: requests.Session, url: str) -> str | None:
    """GET one page. Return None for 404, raise SiteBlockedError on 403, retry transient failures."""
    for attempt in range(len(RETRY_WAITS) + 1):
        last_try = attempt == len(RETRY_WAITS)
        try:
            response = session.get(url, timeout=TIMEOUT_SECONDS)
        except (requests.ConnectionError, requests.Timeout):
            if last_try:
                raise
            time.sleep(RETRY_WAITS[attempt])
            continue
        if response.status_code == 403:
            raise SiteBlockedError(f"403 Forbidden on {url}")
        if response.status_code == 404:
            return None
        if response.status_code == 429 or response.status_code >= 500:
            if last_try:
                raise RuntimeError(f"HTTP {response.status_code} on {url}")
            time.sleep(RETRY_WAITS[attempt])
            continue
        response.raise_for_status()
        return response.content.decode("utf-8", errors="replace")
    raise RuntimeError(f"gave up after retries: {url}")


def polite_get(session: requests.Session, url: str) -> str | None:
    """GET one page, then wait DELAY_SECONDS whatever the outcome."""
    try:
        return get_page(session, url)
    finally:
        time.sleep(DELAY_SECONDS)


def fetch_section(fetch_html: Callable[[str], str | None]) -> list[dict]:
    """Read the Kazakh section page and return one record per recipe card."""
    html = fetch_html(section_url())
    if html is None:
        raise RuntimeError(f"Section page not found: {section_url()}")
    records = parse_section_html(html)
    print(f"Recipe cards on the section page: {len(records)}")
    return records


def fetch_recipes(fetch_html: Callable[[str], str | None], records: list[dict], raw_dir: Path = RAW_DIR) -> tuple[list[dict], list[dict]]:
    """Return (recipes, errors). Trimmed HTML is cached and reused on re-runs."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    recipes: list[dict] = []
    errors: list[dict] = []
    for index, record in enumerate(records, start=1):
        rid = record["rid"]
        cache_path = raw_dir / f"{rid}.html"
        try:
            if cache_path.exists():
                html = cache_path.read_text(encoding="utf-8")
            else:
                page = fetch_html(recipe_url(rid))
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


def write_output(recipes: list[dict], errors: list[dict], out_dir: Path = PROCESSED_DIR) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    today = dt.date.today().isoformat()
    out_path = out_dir / f"{today}_iamcook_kazakhstan_recipes.json"
    payload = {
        "source": "iamcook.ru",
        "category": "Казахстан (раздел)",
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
    parser = argparse.ArgumentParser(description="Collect the Kazakh section of iamcook.ru.")
    parser.add_argument(
        "--cache-only",
        action="store_true",
        help="Export the pages already saved in data/raw/iamcook; no network, no waiting.",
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
    fetch_html = lambda url: polite_get(session, url)  # noqa: E731 - one line keeps the flow readable

    try:
        records = fetch_section(fetch_html)
        if not records:
            print("WARNING: no recipe cards found; the page layout may have changed. Nothing downloaded.")
            return
        recipes, errors = fetch_recipes(fetch_html, records)
    except SiteBlockedError as exc:
        print(f"STOPPED: {exc}")
        print("The site refused access. Partial pages are kept in data/raw/iamcook/ and reused on the next run.")
        return

    write_output(recipes, errors)


if __name__ == "__main__":
    main()
