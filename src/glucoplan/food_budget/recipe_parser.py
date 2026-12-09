"""Parse the ingredients table of a russianfood.com recipe page.

Task: [W1-T2] Recipe base. Owner: Sekenova Balym.

The page has one table with class "ingr". Its rows are:
    - a title row ("Продукты"),
    - sub-headings that end with ":" (for example "Для теста:"),
    - ingredient rows "name - amount unit", or just "name",
    - "*" separator rows, which are skipped.

Amounts are converted to base units: g, ml, pcs, tsp, tbsp, clove. Anything
unknown keeps unit "raw" and the original unit text is put in "note".

Only ingredient names and amounts are returned. Cooking steps and the author's
text are not parsed or stored.
"""
from __future__ import annotations

import re

from bs4 import BeautifulSoup

AMOUNT_RE = re.compile(r"(\d+(?:[.,]\d+)?)(?:\s*-\s*(\d+(?:[.,]\d+)?))?\s*(.*)")


def _num(text: str) -> float:
    return float(text.replace(",", "."))


def _normalize_unit(text: str) -> tuple[str, float]:
    """Return (base unit, factor to multiply the amount by)."""
    s = text.lower().strip().rstrip(".").strip()
    if s == "кг":
        return "g", 1000
    if s in ("г", "гр"):
        return "g", 1
    if s == "мл":
        return "ml", 1
    if s == "л":
        return "ml", 1000
    if s == "шт":
        return "pcs", 1
    if s.startswith("зубч"):
        return "clove", 1
    if s.startswith("ч") and "ложк" in s:
        return "tsp", 1
    if s.startswith("ст") and "ложк" in s:
        return "tbsp", 1
    return "raw", 1


def _parse_line(text: str, section: str) -> dict:
    name, sep, rest = text.rpartition(" - ")
    if not sep:
        name, rest = text, ""
    row = {
        "section": section,
        "name": name.strip(),
        "raw": text,
        "amount_min": None,
        "amount_max": None,
        "unit": None,
        "note": None,
    }
    if not rest:
        return row

    match = AMOUNT_RE.fullmatch(rest.strip())
    if not match:
        row["note"] = rest.strip()  # for example "по желанию"
        return row

    low = _num(match.group(1))
    high = _num(match.group(2)) if match.group(2) else low
    unit_text = match.group(3).strip()
    unit, factor = _normalize_unit(unit_text)
    row["amount_min"] = low * factor
    row["amount_max"] = high * factor
    row["unit"] = unit
    if unit == "raw":
        row["note"] = unit_text
    return row


def parse_ingredients_html(html: str) -> list[dict]:
    """Return one dict per ingredient, in page order."""
    soup = BeautifulSoup(html, "html.parser")
    table = soup.find("table", class_="ingr")
    if table is None:
        raise ValueError("No ingredients table (class 'ingr') found")

    section = "main"
    ingredients: list[dict] = []
    for tr in table.find_all("tr"):
        td = tr.find("td")
        if td is None or td.get("class") and "ingr_title" in td.get("class"):
            continue
        text = " ".join(td.get_text(" ", strip=True).split())
        if not text or text == "*":
            continue
        if text.endswith(":"):
            section = text.rstrip(":").strip()
            continue
        ingredients.append(_parse_line(text, section))
    return ingredients


def build_recipe(html: str, rid: str, title: str, source_url: str) -> dict:
    """Return the record we store for one recipe. No steps, no author text."""
    return {
        "rid": rid,
        "title": title,
        "source_url": source_url,
        "ingredients": parse_ingredients_html(html),
    }
