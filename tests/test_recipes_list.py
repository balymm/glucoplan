"""Tests for the russianfood.com list-page collector ([W1-T2])."""
from pathlib import Path

from glucoplan.food_budget.recipes_list import parse_list_html

FIXTURE = Path(__file__).parent / "fixtures" / "recipes_bytype_fid130.html"


def _records():
    return parse_list_html(FIXTURE.read_text(encoding="utf-8"))


def test_card_count_and_unique_rids():
    records = _records()
    assert len(records) == 50
    rids = [r["rid"] for r in records]
    assert len(set(rids)) == len(rids)


def test_first_card_fields():
    first = _records()[0]
    assert first["rid"] == "121759"
    assert first["title"] == "Бешбармак"
    assert first["source_url"] == "https://www.russianfood.com/recipes/recipe.php?rid=121759"
    assert first["products_on_list"] == [
        "мясо",
        "масло сливочное",
        "лук репчатый",
        "чеснок",
        "соль",
        "перец чёрный",
        "яйца",
        "вода",
        "бульон",
        "мука",
        "масло растительное",
    ]
    assert first["products_truncated"] is False


def test_truncated_product_list_is_flagged():
    by_rid = {r["rid"]: r for r in _records()}
    assert by_rid["141323"]["products_truncated"] is False  # Тушпара, full list
    truncated = [r for r in _records() if r["products_truncated"]]
    assert truncated, "fixture has cards whose product list ends in '...'"
    for card in truncated:
        assert card["products_on_list"], "truncated card should still keep known products"


def test_cards_without_announce_still_have_title_and_products():
    by_rid = {r["rid"]: r for r in _records()}
    salad = by_rid["249"]  # Салат по-казахски, no photo and no announce text
    assert salad["title"] == "Салат по-казахски"
    assert "картофель" in salad["products_on_list"]


def test_no_description_or_photo_fields_are_kept():
    for record in _records():
        assert set(record) == {
            "rid",
            "title",
            "source_url",
            "products_on_list",
            "products_truncated",
        }


PAGE2 = Path(__file__).parent / "fixtures" / "recipes_bytype_fid130_page2.html"


def test_page2_titles_are_read_without_itemprop():
    records = parse_list_html(PAGE2.read_text(encoding="utf-8"))
    assert len(records) == 50
    assert all(r["title"] for r in records), "every card on page 2 needs a title"
    assert records[0]["title"] == "Вермишелевый суп по-казахски"


def test_adjacent_pages_overlap_on_one_card():
    # Page 1 ends with rid 92969 and page 2 starts with it. The collector must
    # dedupe across pages by rid, not rely on page boundaries.
    page1 = {r["rid"] for r in _records()}
    page2 = {r["rid"] for r in parse_list_html(PAGE2.read_text(encoding="utf-8"))}
    assert page1 & page2 == {"92969"}


PAGE4 = Path(__file__).parent / "fixtures" / "recipes_bytype_fid130_page4.html"


def test_last_page_has_47_cards_and_titles():
    # Page 4 is the last page of fid=130 (no "next" link). It has 47 cards.
    records = parse_list_html(PAGE4.read_text(encoding="utf-8"))
    assert len(records) == 47
    assert all(r["title"] for r in records)
    assert records[0]["rid"] == "114769"


def test_all_four_pages_give_192_unique_recipes():
    # Pages overlap at their edges (sort order shifts between requests), so
    # the total is 197 cards but 192 unique recipes.
    fixtures = [
        "recipes_bytype_fid130.html",
        "recipes_bytype_fid130_page2.html",
        "recipes_bytype_fid130_page3.html",
        "recipes_bytype_fid130_page4.html",
    ]
    rids = []
    for name in fixtures:
        path = Path(__file__).parent / "fixtures" / name
        rids += [r["rid"] for r in parse_list_html(path.read_text(encoding="utf-8"))]
    assert len(rids) == 197
    assert len(set(rids)) == 192
