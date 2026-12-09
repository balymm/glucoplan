"""Collect recipe cards from a russianfood.com list page (bytype, fid=130).

Task: [W1-T2] Recipe base. Owner: Sekenova Balym.

Each card is a block with class "in_seen" that wraps a link to
/recipes/recipe.php?rid=N. Inside the card:
    - h3 -> recipe title (page 1 also has itemprop="name"; page 2 does not),
    - span inside div.announce_sub -> "Продукты: ..." (ingredient names only).

Not stored: the announce paragraph (author's text), photos, and any ad
blocks. Amounts are not on the list page, so they come from the recipe page
(recipe_parser.py).
"""
from __future__ import annotations

import re

from bs4 import BeautifulSoup

BASE_URL = "https://www.russianfood.com"
RID_RE = re.compile(r"[?&]rid=(\d+)")
PRODUCTS_PREFIX = "Продукты:"


def _clean(text: str) -> str:
    # &nbsp; arrives as \xa0; replace it explicitly so the result does not
    # depend on how split() treats non-breaking spaces.
    return " ".join(text.replace("\xa0", " ").split())


def _parse_products(announce_sub) -> tuple[list[str], bool]:
    """Return (unique product names in page order, truncated flag)."""
    if announce_sub is None:
        return [], False
    text = _clean(announce_sub.get_text(" ", strip=True))
    if text.startswith(PRODUCTS_PREFIX):
        text = text[len(PRODUCTS_PREFIX):].strip()
    truncated = text.endswith("...") or text.endswith("…")
    text = text.rstrip(".…").strip()

    seen: set[str] = set()
    products: list[str] = []
    for part in text.split(","):
        name = part.strip().lower()
        if name and name not in seen:
            seen.add(name)
            products.append(name)
    return products, truncated


def parse_list_html(html: str) -> list[dict]:
    """Return one record per recipe card on the list page, in page order.

    Cards without a recipe link are skipped. Duplicate rids on the same page
    are kept once (first occurrence wins).
    """
    soup = BeautifulSoup(html, "html.parser")
    records: list[dict] = []
    seen_rids: set[str] = set()

    for card in soup.find_all("div", class_="in_seen"):
        link = card.find("a", href=RID_RE)
        if link is None:
            continue
        match = RID_RE.search(link["href"])
        rid = match.group(1)
        if rid in seen_rids:
            continue
        seen_rids.add(rid)

        # Page 1 marks the title with itemprop="name"; page 2 does not. The
        # card has one h3, so take the first one.
        title_tag = card.find("h3")
        title = _clean(title_tag.get_text()) if title_tag else ""

        announce_sub = card.find("div", class_="announce_sub")
        products, truncated = _parse_products(announce_sub)

        records.append(
            {
                "rid": rid,
                "title": title,
                "source_url": f"{BASE_URL}/recipes/recipe.php?rid={rid}",
                "products_on_list": products,
                "products_truncated": truncated,
            }
        )
    return records
