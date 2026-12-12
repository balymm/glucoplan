"""Parse povarenok.ru recipe cards and ingredient lists.

Task: [W1-T2] Recipe base, second source. Owner: Sekenova Balym.
Permission: written reply from ООО «МедиаФорт» (владелец портала) on 9 December 2026
covers recipe names, ingredient lists and amounts for the research and
educational model. Delay between requests: at least 3 seconds.

List card (article.item-bl): recipe id in data-recipe, title in h2 link.
List pages: page 1 is the kitchen URL, page N is the kitchen URL + "~N/".
Recipe page: h1 (title) and div.ingredients-bl with one li per ingredient:
    <li itemprop="recipeIngredient"> <a><span>name</span></a> [/ <a>alt</a>]
        (note in parentheses) — <span>amount unit</span></li>

Not stored: cooking steps, photos, descriptions, comments, nutrition data,
user names. Every record keeps source_url for attribution.
"""
from __future__ import annotations

import re

from bs4 import BeautifulSoup

BASE_URL = "https://www.povarenok.ru"
KITCHEN_PATH = "/recipes/kitchen/101/"  # Русская кухня
DASH = "—"
# One number: "2", "1,5", "1/2" or a mixed "1 1/2".
NUMBER = r"(\d+\s+\d+/\d+|\d+/\d+|\d+(?:[.,]\d+)?)"
AMOUNT_RE = re.compile(rf"{NUMBER}(?:\s*-\s*{NUMBER})?\s*(.*)")


def list_page_url(page: int) -> str:
    """Page 1 is the kitchen URL; page N is the kitchen URL with ~N/ (the site's own pagination)."""
    base = f"{BASE_URL}{KITCHEN_PATH}"
    return base if page == 1 else f"{base}~{page}/"


def _num(text: str) -> float:
    """'2' -> 2.0, '1/2' -> 0.5, '1 1/2' -> 1.5, '1,5' -> 1.5."""
    text = " ".join(text.replace(",", ".").split())
    if " " in text:
        whole, fraction = text.split(" ", 1)
        return float(whole) + _num(fraction)
    if "/" in text:
        top, bottom = text.split("/")
        return float(top) / float(bottom)
    return float(text)


def _normalize_unit(text: str) -> tuple[str, float]:
    """Return (base unit, factor). 'стак.' stays a cup: the site defines it as 225 ml in the note."""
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
    if s.startswith("стак"):
        return "cup", 1
    if s.startswith("ч") and "л" in s:
        return "tsp", 1
    if s.startswith("ст") and "л" in s:
        return "tbsp", 1
    return "raw", 1


def _first_parenthetical(text: str) -> str | None:
    """Text inside the first (...) group, keeping nested brackets whole. None if absent or unbalanced."""
    start = text.find("(")
    if start == -1:
        return None
    depth = 0
    for index in range(start, len(text)):
        if text[index] == "(":
            depth += 1
        elif text[index] == ")":
            depth -= 1
            if depth == 0:
                return text[start + 1 : index].strip() or None
    return None


def _parse_li(li) -> dict:
    name_link = li.find("a")
    name = name_link.get_text(" ", strip=True) if name_link else li.get_text(" ", strip=True)

    # The amount is the direct <span> child of li; ingredient names sit inside <a>.
    amount_span = None
    for span in li.find_all("span", recursive=False):
        amount_span = span
    amount_text = " ".join(amount_span.get_text(" ", strip=True).split()) if amount_span else ""

    full = " ".join(li.get_text(" ", strip=True).split())
    head = full
    if amount_text and full.endswith(amount_text):
        head = full[: -len(amount_text)].rstrip(" " + DASH)

    notes = []
    inside = _first_parenthetical(head)
    if inside:
        notes.append(inside)
    alternatives = [a.get_text(" ", strip=True) for a in li.find_all("a")[1:]]
    if alternatives:
        notes.append("альтернатива: " + ", ".join(alternatives))

    row = {
        "section": "main",
        "name": name,
        "raw": full,
        "amount_min": None,
        "amount_max": None,
        "unit": None,
        "note": "; ".join(notes) or None,
    }
    if not amount_text:
        return row

    match = AMOUNT_RE.fullmatch(amount_text)
    if not match:
        row["note"] = "; ".join(filter(None, [row["note"], amount_text]))
        return row

    low = _num(match.group(1))
    high = _num(match.group(2)) if match.group(2) else low
    unit_text = match.group(3).strip()
    unit, factor = _normalize_unit(unit_text)
    row["amount_min"] = round(low * factor, 4)
    row["amount_max"] = round(high * factor, 4)
    row["unit"] = unit
    if unit == "raw" and unit_text:
        row["note"] = "; ".join(filter(None, [row["note"], unit_text]))
    return row


def parse_list_html(html: str) -> list[dict]:
    """Return one record per recipe card: rid, title, source_url. Duplicates on a page are dropped."""
    soup = BeautifulSoup(html, "html.parser")
    records: list[dict] = []
    seen: set[str] = set()
    for card in soup.find_all("article", class_="item-bl"):
        holder = card.find(attrs={"data-recipe": True})
        if holder is None:
            continue
        rid = holder["data-recipe"]
        if rid in seen:
            continue
        seen.add(rid)
        title_link = card.find("h2")
        title = title_link.get_text(" ", strip=True) if title_link else ""
        records.append({"rid": rid, "title": title, "source_url": f"{BASE_URL}/recipes/show/{rid}/"})
    return records


def trim_recipe_html(html: str) -> str:
    """Keep only the title and the ingredient list.

    Steps, photos, comments and ads are dropped here, before anything is cached to disk.
    """
    soup = BeautifulSoup(html, "html.parser")
    h1 = soup.find("h1", itemprop="name")
    block = soup.find("div", class_="ingredients-bl")
    if block is None:
        raise ValueError("No ingredients block (div.ingredients-bl) found")
    title = str(h1) if h1 is not None else "<h1></h1>"
    return f"<html><body>{title}{block}</body></html>"


def parse_recipe_html(html: str, rid: str, source_url: str) -> dict:
    """Return the stored record for one recipe: title and ingredients with amounts. No steps."""
    soup = BeautifulSoup(html, "html.parser")
    h1 = soup.find("h1", itemprop="name")
    title = h1.get_text(" ", strip=True) if h1 else ""
    block = soup.find("div", class_="ingredients-bl")
    if block is None:
        raise ValueError("No ingredients block (div.ingredients-bl) found")
    ingredients = [_parse_li(li) for li in block.find_all("li", itemprop="recipeIngredient")]
    return {"rid": rid, "title": title, "source_url": source_url, "ingredients": ingredients}
