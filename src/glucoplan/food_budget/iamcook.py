"""Parse iamcook.ru recipe cards of the Kazakh cuisine section and their ingredient lists.

Task: [W1-T2] Recipe base, third source. Owner: Sekenova Balym.
Permission: written reply from the administration of iamcook.ru (ООО «Аймкук») on
12 December 2026, for the recipes of the section «Казахстан»: names, ingredient lists,
amounts and source links, for the research and the educational model. Conditions:
at least 3 seconds between requests, no photos or cooking steps, back-links to
iamcook.ru, non-commercial use.

Section page: one card per recipe (div.recblockwide). The title link is in
    div.info > div.header > a[href="/showrecipe/<id>"].
Recipe page: h1 (title) and div.ingredients with one <p> per ingredient:
    <p><a>name</a> - amount unit (note)</p>
    A <strong> or a loose line ending with ":" starts a group ("Для теста").
    The same block also holds ul.ilparams (calories and time), which is dropped.

Not stored: cooking steps, photos, descriptions, comments, ratings, author names,
nutrition data. Every record keeps source_url for attribution.
"""
from __future__ import annotations

import re

from bs4 import BeautifulSoup, NavigableString, Tag

# Helpers shared with the povarenok parser: number and unit reading are the same.
from glucoplan.food_budget.povarenok import AMOUNT_RE, _normalize_unit, _num

BASE_URL = "https://www.iamcook.ru"
SECTION_PATH = "/country/kazakhstan"  # раздел «Казахстан»
SEPARATOR_RE = re.compile(r"\s+[-–—]\s+")  # " - ", " – ", " — " between name and amount
NOTE_SPLIT_RE = re.compile(r"\s+(?=\+|на\s)")  # " + подпыл", " на 2 кг" after the unit
SKIP_GROUP_LABELS = {"ингредиенты"}


def section_url() -> str:
    return f"{BASE_URL}{SECTION_PATH}"


def recipe_url(rid: str) -> str:
    return f"{BASE_URL}/showrecipe/{rid}"


def _clean(text: str) -> str:
    """Collapse all whitespace, including non-breaking spaces."""
    return " ".join(text.split())


def _split_parenthetical(text: str) -> tuple[str, str | None]:
    """Remove the first (...) group and return (rest, inside). Nested brackets stay whole."""
    start = text.find("(")
    if start == -1:
        return text, None
    depth = 0
    for index in range(start, len(text)):
        if text[index] == "(":
            depth += 1
        elif text[index] == ")":
            depth -= 1
            if depth == 0:
                inside = text[start + 1 : index].strip() or None
                return (text[:start] + text[index + 1 :]).strip(), inside
    return text, None  # unbalanced brackets: keep the text as it is


def _amount_fields(amount_text: str) -> dict:
    """Split an amount such as '2 стакана', '500-700 г (сколько возьмёт)' or '3,5 стакана + подпыл'."""
    fields = {"amount_min": None, "amount_max": None, "unit": None, "notes": []}
    core, inside = _split_parenthetical(amount_text)
    if inside:
        fields["notes"].append(inside)
    if core.lower().startswith("около "):
        fields["notes"].append("около")
        core = core[len("около ") :]
    if not core:
        return fields

    match = AMOUNT_RE.fullmatch(core)
    if not match:
        fields["notes"].append(core)  # "по вкусу", "для жарки", "по желанию"
        return fields

    unit_text = match.group(3).strip()
    if "по вкусу" in unit_text:  # "1 щепотка по вкусу": no fixed amount
        fields["notes"].append(core)
        return fields

    split = NOTE_SPLIT_RE.search(unit_text)
    if split:
        fields["notes"].append(unit_text[split.start() :].strip())
        unit_text = unit_text[: split.start()].strip()

    low = _num(match.group(1))
    high = _num(match.group(2)) if match.group(2) else low
    unit, factor = _normalize_unit(unit_text)
    fields["amount_min"] = round(low * factor, 4)
    fields["amount_max"] = round(high * factor, 4)
    fields["unit"] = unit
    if unit == "raw" and unit_text:
        fields["notes"].append(unit_text)
    return fields


def _parse_p(p: Tag, section: str) -> dict:
    full = _clean(p.get_text(" "))
    parts = SEPARATOR_RE.split(full, maxsplit=1)
    if len(parts) == 2:
        name, amount_text = parts[0].strip(), parts[1].strip()
    else:
        name, amount_text = full, ""
    fields = _amount_fields(amount_text) if amount_text else {"amount_min": None, "amount_max": None, "unit": None, "notes": []}
    return {
        "section": section,
        "name": name,
        "raw": full,
        "amount_min": fields["amount_min"],
        "amount_max": fields["amount_max"],
        "unit": fields["unit"],
        "note": "; ".join(fields["notes"]) or None,
    }


def _ingredient_rows(block: Tag) -> list[dict]:
    """Walk the block in document order: <p> lines are ingredients, group labels set the section."""
    rows: list[dict] = []
    section = "main"
    for node in block.descendants:
        if isinstance(node, Tag):
            if node.name == "p":
                row = _parse_p(node, section)
                if row["raw"]:
                    rows.append(row)
            elif node.name == "strong":
                label = _clean(node.get_text(" ")).rstrip(":").strip()
                if label and label.lower() not in SKIP_GROUP_LABELS:
                    section = label
        elif type(node) is NavigableString and node.parent is not None and node.parent.name == "div":
            text = _clean(str(node))
            if text.endswith(":") and len(text) <= 60:
                label = text.rstrip(":").strip()
                if label and label.lower() not in SKIP_GROUP_LABELS:
                    section = label
    return rows


def parse_section_html(html: str) -> list[dict]:
    """Return one record per recipe card: rid, title, source_url. Duplicates are dropped."""
    soup = BeautifulSoup(html, "html.parser")
    records: list[dict] = []
    seen: set[str] = set()
    for header in soup.select("div.info div.header"):
        link = header.find("a", href=True)
        if link is None:
            continue
        match = re.fullmatch(r"/showrecipe/(\d+)", link["href"].strip())
        if match is None:
            continue
        rid = match.group(1)
        if rid in seen:
            continue
        seen.add(rid)
        records.append({"rid": rid, "title": _clean(link.get_text(" ")), "source_url": recipe_url(rid)})
    return records


def trim_recipe_html(html: str) -> str:
    """Keep only the title and the ingredient block.

    Steps, photos, comments, ratings and nutrition are dropped here, before anything is cached to disk.
    """
    soup = BeautifulSoup(html, "html.parser")
    block = soup.find("div", class_="ingredients")
    if block is None:
        raise ValueError("No ingredients block (div.ingredients) found")
    for junk in block.select("ul.ilparams"):
        junk.decompose()
    h1 = soup.find("h1")
    title = str(h1) if h1 is not None else "<h1></h1>"
    return f"<html><body>{title}{block}</body></html>"


def parse_recipe_html(html: str, rid: str, source_url: str) -> dict:
    """Return the stored record for one recipe: title and ingredients with amounts. No steps."""
    soup = BeautifulSoup(html, "html.parser")
    h1 = soup.find("h1")
    title = _clean(h1.get_text(" ")) if h1 is not None else ""
    block = soup.find("div", class_="ingredients")
    if block is None:
        raise ValueError("No ingredients block (div.ingredients) found")
    ingredients = _ingredient_rows(block)
    if not ingredients:
        raise ValueError("No ingredient lines found in div.ingredients")
    return {"rid": rid, "title": title, "source_url": source_url, "ingredients": ingredients}
