"""Daily snapshot of the Wolt Market assortment (Almaty).

Task: [W1-T1] Wolt scraper. Owner: Sekenova Balym.

Endpoint, found in browser DevTools (GET, no login needed):
    https://consumer-api.wolt.com/consumer-api/consumer-assortment/v1/
    venues/slug/{venue}/assortment/categories/slug/{category}?language=ru

Category slugs (menucategory-N) change over time, so a run scans every slug in
SCAN_RANGE. Each response gives the category's name and id, which are used to
decide whether it is kept (see EXCLUDED_CATEGORY_NAMES).

Each response holds up to 50 items. If metadata.next_page_token is set, the next
page is requested with &page_token=<token> until the token is null.

Prices in the API are in tiyn (1/100 tenge): price 199000 -> 1 990 KZT.
Unit prices (unit_price.price) use the same convention.

Run from the repo root (takes about 10 minutes, because of the pause between requests):
    python src/glucoplan/food_budget/wolt_scraper.py

Output:
    data/raw/<date>/<venue>__<slug>.json            raw page 1 of each kept category
    data/raw/<date>/<venue>__<slug>__p<n>.json      raw pages 2, 3, ...
    data/processed/<date>_<venue>.csv               flat table, one row per product
    data/processed/<date>_<venue>.json              same products plus category summary

Be polite: one request at a time with a pause between them. Check Wolt's
terms for your country before running this on a schedule.
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import logging
import time
from pathlib import Path

import requests

BASE_URL = (
    "https://consumer-api.wolt.com/consumer-api/consumer-assortment/v1/"
    "venues/slug/{venue}/assortment/categories/slug/{category}"
)
VENUE = "wolt-market-shevchenko"
SCAN_RANGE = range(1, 301)  # menucategory-1 … -300; empty slugs are skipped

# Categories dropped by name (exact match with the name in the API).
# Discounts and "new" are mixed lists: their items are in their own categories too.
EXCLUDED_CATEGORY_NAMES = {
    # service lists
    "Скидки дня",
    "Скидки",
    "Новое",
    # alcohol
    "Светлое пиво",
    "Темное пиво",
    "Сидр и эль",
    "Ароматизированное пиво",
    "Белое вино",
    "Красное вино",
    "Розовое вино",
    "Игристое вино, шампанское",
    "Ароматизированное, фруктовое вино",
    "Водка",
    "Ром",
    "Виски",
    "Коньяк, Бренди",
    "Ликеры",
    "Аперитив",
    "Джин",
    "Саке, соджу и макколи",
    "Другие спиртные напитки",
    # household
    "Туалетная бумага",
    "Вытяжные салфетки",
    "Влажные и сухие салфетки",
    "Столовые салфетки",
    "Все для стирки",
    "Мусорные пакеты",
    "Товары для мытья посуды",
    "Инвентарь для уборки",
    "Чистящие средства для кухни",
    "Средства для чистки труб",
    "Средства для унитазов",
    "Чистящие средства для дома, ванны",
    "Автохимия",
    "Товары для дома",
    "Уход за одеждой",
    "Батарейки и лампочки",
    "Уход за обувью",
    "Одноразовая посуда",
    "Свечи и интерьер",
    "Диффузеры и освежители воздуха",
    "Канцелярия",
    "Средства от насеклмых",
    # personal care and hygiene
    "Шампунь, уход за волосами",
    "Гели для душа",
    "Мыло",
    "Уход за лицом",
    "Уход за телом",
    "Уход за полостью рта",
    "Зубные щетки и аксессуары",
    "Станки, лезвия и товары для удаления волос",
    "Женская гигиена",
    "Дезодоранты и парфюмерия",
    "Ушные палочки, диски и ваты",
    "Презервативы и смазки",
    "Подгузники и пеленки",
    # baby non-food
    "Подгузники",
    "Детское мыло, шампуни и гели",
    "Влажные салфетки и полотенца",
    "Прорезыватели, пустышки и игрушки",
    "Детская стирка",
    # pet food
    "Корм для кошек",
    "Корм для собак",
}

MAX_PAGES = 50  # safety cap per category
LANGUAGE = "ru"
DELAY_SECONDS = 1.5
TIMEOUT_SECONDS = 20
MAX_RETRIES = 3
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
    ),
    "Accept": "application/json",
}
CSV_FIELDS = [
    "date",
    "venue",
    "category_slug",
    "category_name",
    "item_id",
    "name",
    "description",
    "unit_info",
    "price_kzt",
    "original_price_kzt",
    "has_discount",
    "unit",
    "unit_price_kzt",
    "ean",
    "stock",
    "vat_percentage",
    "allowed_delivery_methods",
    "dietary_preferences",
    "is_wolt_plus_only",
    "max_quantity_per_purchase",
    "min_quantity_per_purchase",
    "has_options",
    "sell_by_weight",
    "product_hierarchy_tags",
    "image_url",
    "checksum",
    "fetched_at",
]

# This file lives at src/glucoplan/food_budget/, so the repo root is parents[3].
ROOT = Path(__file__).resolve().parents[3]
RAW_DIR = ROOT / "data" / "raw"
PROCESSED_DIR = ROOT / "data" / "processed"

log = logging.getLogger("wolt_scraper")


def _get_json(session: requests.Session, url: str, params: dict) -> dict | None:
    """GET one JSON page with retries. Returns None on 404."""
    for attempt in range(1, MAX_RETRIES + 1):
        resp = session.get(url, params=params, timeout=TIMEOUT_SECONDS)
        if resp.status_code == 404:
            return None
        if resp.status_code == 429 or resp.status_code >= 500:
            wait = 10 * attempt
            log.warning("HTTP %s for %s, retrying in %ss", resp.status_code, url, wait)
            time.sleep(wait)
            continue
        resp.raise_for_status()
        return resp.json()
    raise RuntimeError(f"Gave up on {url} after {MAX_RETRIES} attempts")


def fetch_category_pages(session: requests.Session, venue: str, category: str) -> list[dict]:
    """Return every page of one category, in order. Empty list if the category does not exist."""
    url = BASE_URL.format(venue=venue, category=category)
    pages: list[dict] = []
    params: dict = {"language": LANGUAGE}
    while len(pages) < MAX_PAGES:
        data = _get_json(session, url, params)
        time.sleep(DELAY_SECONDS)
        if data is None:
            break
        pages.append(data)
        token = (data.get("metadata") or {}).get("next_page_token")
        if not token:
            return pages
        params = {"language": LANGUAGE, "page_token": token}
    if pages:
        log.warning("%s: stopped after %d pages with a next_page_token still set", category, len(pages))
    return pages


def _kzt(tiyn: int | None) -> float | None:
    """Convert tiyn to tenge. None stays None."""
    return None if tiyn is None else tiyn / 100


def _join(values: list | None) -> str:
    """Join a list field into one cell, for example 'homedelivery;takeaway'."""
    return ";".join(str(v) for v in (values or []))


def to_rows(data: dict, date: str, venue: str, category: str, fetched_at: str) -> list[dict]:
    """Flatten one category (all pages merged) into one row per product."""
    category_name = (data.get("category") or {}).get("name", "")
    rows = []
    for item in data.get("items", []):
        unit = item.get("unit_price") or {}
        price = item.get("price")
        original = item.get("original_price")
        images = item.get("images") or []
        rows.append(
            {
                "date": date,
                "venue": venue,
                "category_slug": category,
                "category_name": category_name,
                "item_id": item.get("id"),
                "name": item.get("name"),
                "description": item.get("description"),
                "unit_info": item.get("unit_info"),
                "price_kzt": _kzt(price),
                "original_price_kzt": _kzt(original),
                "has_discount": original is not None and original != price,
                "unit": unit.get("unit"),
                "unit_price_kzt": _kzt(unit.get("price")),
                "ean": item.get("barcode_gtin"),
                "stock": item.get("purchasable_balance"),
                "vat_percentage": item.get("vat_percentage"),
                "allowed_delivery_methods": _join(item.get("allowed_delivery_methods")),
                "dietary_preferences": _join(item.get("dietary_preferences")),
                "is_wolt_plus_only": item.get("is_wolt_plus_only"),
                "max_quantity_per_purchase": item.get("max_quantity_per_purchase"),
                "min_quantity_per_purchase": item.get("min_quantity_per_purchase"),
                "has_options": bool(item.get("options")),
                "sell_by_weight": item.get("sell_by_weight_config") is not None,
                "product_hierarchy_tags": _join(item.get("product_hierarchy_tags")),
                "image_url": images[0].get("url") if images else None,
                "checksum": item.get("checksum"),
                "fetched_at": fetched_at,
            }
        )
    return rows


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    now = dt.datetime.now().astimezone()
    today = now.date().isoformat()
    fetched_at = now.isoformat(timespec="seconds")

    raw_dir = RAW_DIR / today
    raw_dir.mkdir(parents=True, exist_ok=True)
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)

    session = requests.Session()
    session.headers.update(HEADERS)

    rows: list[dict] = []
    categories_kept: list[dict] = []
    categories_excluded: list[dict] = []
    empty_slugs: list[str] = []

    for i in SCAN_RANGE:
        slug = f"menucategory-{i}"
        pages = fetch_category_pages(session, VENUE, slug)
        if not any(page.get("items") for page in pages):
            empty_slugs.append(slug)
            continue

        category = pages[0].get("category") or {}
        name = category.get("name", "")
        category_id = category.get("id")
        item_count = sum(len(page.get("items", [])) for page in pages)
        summary = {"slug": slug, "id": category_id, "name": name, "pages": len(pages), "items": item_count}

        if name in EXCLUDED_CATEGORY_NAMES:
            categories_excluded.append(summary)
            log.info("%s: %s, %d items (excluded)", slug, name, item_count)
            continue

        for n, page in enumerate(pages, start=1):
            file_name = f"{VENUE}__{slug}.json" if n == 1 else f"{VENUE}__{slug}__p{n}.json"
            (raw_dir / file_name).write_text(
                json.dumps(page, ensure_ascii=False, indent=2), encoding="utf-8"
            )

        items: list[dict] = []
        for page in pages:
            items.extend(page.get("items", []))
        categories_kept.append(summary)
        rows.extend(to_rows({"category": category, "items": items}, today, VENUE, slug, fetched_at))
        log.info("%s: %s, %d page(s), %d items", slug, name, len(pages), item_count)

    # The same product can appear in two kept categories. Keep the first occurrence.
    seen: set[str] = set()
    unique_rows: list[dict] = []
    for row in rows:
        if row["item_id"] in seen:
            continue
        seen.add(row["item_id"])
        unique_rows.append(row)
    duplicates_removed = len(rows) - len(unique_rows)
    rows = unique_rows

    log.info(
        "Kept categories: %d. Excluded: %d. Empty slugs: %d. Duplicates removed: %d.",
        len(categories_kept),
        len(categories_excluded),
        len(empty_slugs),
        duplicates_removed,
    )

    if not rows:
        log.error("No products found. Check the endpoint and VENUE slug.")
        return

    csv_path = PROCESSED_DIR / f"{today}_{VENUE}.csv"
    with csv_path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_FIELDS)
        writer.writeheader()
        writer.writerows(rows)

    json_path = PROCESSED_DIR / f"{today}_{VENUE}.json"
    payload = {
        "date": today,
        "venue": VENUE,
        "fetched_at": fetched_at,
        "product_count": len(rows),
        "duplicates_removed": duplicates_removed,
        "categories_kept": categories_kept,
        "categories_excluded": categories_excluded,
        "empty_slugs": empty_slugs,
        "products": rows,
    }
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    log.info("Wrote %d products to %s and %s", len(rows), csv_path, json_path)


if __name__ == "__main__":
    main()
