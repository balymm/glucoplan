"""Collect all recipes of russianfood.com category fid=130 (Kazakh cuisine).

Task: [W1-T2] Recipe base. Owner: Sekenova Balym.

Run on your own computer, from the repo root:
    python src/glucoplan/food_budget/recipes_fetch.py

What it does:
    1. Walks the list pages (page 1, 2, ...) and stops at the first page that
       gives no new recipe id (rid). Expected: 4 pages, 192 unique recipes.
    2. Downloads each recipe page with a delay (DELAY_SECONDS).
    3. Saves the raw HTML to data/raw/russianfood/<rid>.html (git-ignored).
    4. Parses the ingredients table and writes one JSON file to
       data/processed/<date>_russianfood_recipes.json.

Limits (from robots.txt and the site's permission):
    - only /recipes/ pages are requested, never recipe_prn.php;
    - one request at a time, with a delay between requests;
    - on 429 or 5xx the script waits and retries a few times, then records
      the error and moves on.

Not stored: cooking steps, photos, and the author's text. Every record keeps
source_url for attribution.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import time
from pathlib import Path

import requests

from glucoplan.food_budget.recipe_parser import build_recipe
from glucoplan.food_budget.recipes_list import BASE_URL, parse_list_html

CATEGORY_FID = 130
DELAY_SECONDS = 1.5
TIMEOUT_SECONDS = 20
MAX_RETRIES = 3
MAX_LIST_PAGES = 20  # safety stop; the category has 4 pages today
USER_AGENT = "GlucoPlan-student-project/1.0 (KBTU; contact: Sekenova Balym)"

RAW_DIR = Path("data/raw/russianfood")
PROCESSED_DIR = Path("data/processed")


class SiteBlockedError(RuntimeError):
    """The site answered 403 Forbidden: stop the run instead of sending more requests."""


def list_url(page: int) -> str:
    # Page 1 has no page parameter. The "#rcp_list" fragment is not sent.
    if page == 1:
        return f"{BASE_URL}/recipes/bytype/?fid={CATEGORY_FID}"
    return f"{BASE_URL}/recipes/bytype/?fid={CATEGORY_FID}&page={page}"


def recipe_url(rid: str) -> str:
    return f"{BASE_URL}/recipes/recipe.php?rid={rid}"


CHARSET_RE = re.compile(rb"charset=[\"']?([A-Za-z0-9_-]+)", re.IGNORECASE)


def decode_page(content: bytes) -> str:
    """Decode page bytes. russianfood.com sends windows-1251 (cp1251).

    The charset is read from the first 4 KB of the page (the <meta> tag), and
    falls back to cp1251, not UTF-8, because the site is Russian.
    """
    match = CHARSET_RE.search(content[:4096])
    charset = match.group(1).decode("ascii") if match else "cp1251"
    try:
        return content.decode(charset)
    except (UnicodeDecodeError, LookupError):
        return content.decode("cp1251", errors="replace")


def get_html(session: requests.Session, url: str) -> str | None:
    """GET a page. Return None for 404, raise SiteBlockedError on 403, retry 429 and 5xx."""
    for attempt in range(1, MAX_RETRIES + 1):
        response = session.get(url, timeout=TIMEOUT_SECONDS)
        if response.status_code == 403:
            raise SiteBlockedError(f"403 Forbidden on {url}")
        if response.status_code == 404:
            return None
        if response.status_code == 429 or response.status_code >= 500:
            time.sleep(10 * attempt)
            continue
        response.raise_for_status()
        return decode_page(response.content)
    raise RuntimeError(f"gave up after {MAX_RETRIES} tries: {url}")


def collect_list(fetch_page) -> list[dict]:
    """Walk list pages until one gives no new rid.

    fetch_page(page) returns the HTML of that list page, or None when the page
    does not exist. Pages can overlap at their edges (the sort order shifts),
    so duplicates are dropped by rid, first occurrence kept.
    """
    seen: dict[str, dict] = {}
    for page in range(1, MAX_LIST_PAGES + 1):
        html = fetch_page(page)
        if html is None:
            break
        new = 0
        for record in parse_list_html(html):
            if record["rid"] not in seen:
                seen[record["rid"]] = record
                new += 1
        if new == 0:
            break
    return list(seen.values())


def fetch_recipes(session: requests.Session, records: list[dict]) -> tuple[list[dict], list[dict]]:
    """Return (recipes, errors). Raw HTML is kept on disk and reused on re-runs."""
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    recipes: list[dict] = []
    errors: list[dict] = []

    for index, record in enumerate(records, start=1):
        rid = record["rid"]
        raw_path = RAW_DIR / f"{rid}.html"
        try:
            if raw_path.exists():
                html = raw_path.read_text(encoding="utf-8")
            else:
                html = get_html(session, recipe_url(rid))
                if html is None:
                    errors.append({"rid": rid, "error": "404"})
                    continue
                raw_path.write_text(html, encoding="utf-8")
                time.sleep(DELAY_SECONDS)
            recipe = build_recipe(html, rid=rid, title=record["title"], source_url=record["source_url"])
            recipes.append(recipe)
        except SiteBlockedError:
            raise
        except Exception as exc:  # keep going; the error is written to the output
            errors.append({"rid": rid, "error": f"{type(exc).__name__}: {exc}"})
        print(f"[{index}/{len(records)}] rid {rid}: {record['title']}")

    return recipes, errors


def main() -> None:
    session = requests.Session()
    session.headers["User-Agent"] = USER_AGENT

    def fetch_page(page: int) -> str | None:
        html = get_html(session, list_url(page))
        time.sleep(DELAY_SECONDS)
        return html

    records = collect_list(fetch_page)
    print(f"Unique recipes on the list: {len(records)}")

    recipes, errors = fetch_recipes(session, records)

    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    today = dt.date.today().isoformat()
    out_path = PROCESSED_DIR / f"{today}_russianfood_recipes.json"
    payload = {
        "source": "russianfood.com",
        "category": f"bytype fid={CATEGORY_FID}",
        "fetched_on": today,
        "recipe_count": len(recipes),
        "error_count": len(errors),
        "errors": errors,
        "recipes": recipes,
    }
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Saved {len(recipes)} recipes, {len(errors)} errors -> {out_path}")


if __name__ == "__main__":
    main()
