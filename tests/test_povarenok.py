from pathlib import Path

import pytest

from glucoplan.food_budget.povarenok import list_page_url, parse_list_html, parse_recipe_html, trim_recipe_html
from glucoplan.food_budget.povarenok_fetch import collect_list, load_cached_recipes

FIXTURES = Path(__file__).parent / "fixtures"
RECIPE_URL = "https://www.povarenok.ru/recipes/show/23856/"


def _read(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def _recipe() -> dict:
    return parse_recipe_html(_read("povarenok_recipe_23856_ingredients.html"), rid="23856", source_url=RECIPE_URL)


def _single_ingredient(li_html: str) -> dict:
    html = (
        '<html><body><h1 itemprop="name">Тест</h1><div class="ingredients-bl"><ul>'
        + li_html
        + "</ul></div></body></html>"
    )
    return parse_recipe_html(html, rid="1", source_url=RECIPE_URL)["ingredients"][0]


def test_list_card_gives_rid_title_and_source_url():
    records = parse_list_html(_read("povarenok_list_card.html"))
    assert len(records) == 1
    assert records[0]["rid"] == "23856"
    assert records[0]["title"] == "Правильное тесто для вареников и пельменей"
    assert records[0]["source_url"] == RECIPE_URL


def test_recipe_title_and_ingredient_count():
    recipe = _recipe()
    assert recipe["title"] == "Правильное тесто для вареников и пельменей"
    assert len(recipe["ingredients"]) == 6


def test_amounts_and_units_of_first_ingredients():
    flour, milk, water, egg, oil, salt = _recipe()["ingredients"]

    assert flour["name"] == "Мука пшеничная"
    assert (flour["amount_min"], flour["amount_max"], flour["unit"]) == (2.0, 3.0, "cup")
    assert "альтернатива: Мука" in flour["note"]
    assert "стакан = 225 мл" in flour["note"]

    assert milk["name"] == "Молоко"
    assert (milk["amount_min"], milk["amount_max"], milk["unit"]) == (0.5, 0.5, "cup")

    assert water["name"] == "Вода"
    assert (water["amount_min"], water["unit"]) == (0.3333, "cup")

    assert egg["name"] == "Яйцо куриное"
    assert (egg["amount_min"], egg["unit"]) == (1.0, "pcs")

    assert oil["name"] == "Масло растительное"
    assert (oil["amount_min"], oil["unit"]) == (1.0, "tsp")

    assert salt["name"] == "Соль"
    assert (salt["amount_min"], salt["unit"]) == (1.0, "tsp")


def test_no_steps_or_description_are_stored():
    assert set(_recipe()) == {"rid", "title", "source_url", "ingredients"}


def test_trim_drops_steps_before_caching():
    html = (
        '<html><body><h1 itemprop="name">Тест</h1>'
        '<div class="cooking-bl"><p>STEP_TEXT_SHOULD_NOT_BE_KEPT</p></div>'
        '<div class="ingredients-bl"><ul><li itemprop="recipeIngredient">'
        '<a><span>Соль</span></a> — <span>1 ч. л.</span></li></ul></div></body></html>'
    )
    trimmed = trim_recipe_html(html)
    assert "STEP_TEXT_SHOULD_NOT_BE_KEPT" not in trimmed
    recipe = parse_recipe_html(trimmed, rid="1", source_url=RECIPE_URL)
    assert recipe["ingredients"][0]["unit"] == "tsp"


def test_trim_fails_without_ingredients_block():
    with pytest.raises(ValueError):
        trim_recipe_html('<html><body><h1 itemprop="name">Тест</h1></body></html>')


def test_mixed_number_is_one_and_a_half_cups():
    row = _single_ingredient(
        '<li itemprop="recipeIngredient"><a><span>Молоко сухое</span></a> — <span>1 1/2 стак.</span></li>'
    )
    assert (row["amount_min"], row["amount_max"], row["unit"], row["note"]) == (1.5, 1.5, "cup", None)


def test_mixed_number_with_non_breaking_space():
    row = _single_ingredient(
        '<li itemprop="recipeIngredient"><a><span>Сахар</span></a> — <span>1\xa01/2 стак.</span></li>'
    )
    assert (row["amount_min"], row["unit"]) == (1.5, "cup")


def test_nested_brackets_stay_in_the_note():
    row = _single_ingredient(
        '<li itemprop="recipeIngredient"><a><span>Сахар</span></a>'
        " (в тесто - 1 стак. (180-200 г), для глазури - 5 ст.л.) — <span>1,5 стак.</span></li>"
    )
    assert row["note"] == "в тесто - 1 стак. (180-200 г), для глазури - 5 ст.л."
    assert (row["amount_min"], row["unit"]) == (1.5, "cup")


def test_bread_note_keeps_inner_brackets():
    row = _single_ingredient(
        '<li itemprop="recipeIngredient"><a><span>Хлеб</span></a>'
        " (бородинский (2 буханки)) — <span>800 г</span></li>"
    )
    assert row["note"] == "бородинский (2 буханки)"
    assert (row["amount_min"], row["unit"]) == (800.0, "g")


def test_third_is_rounded():
    row = _single_ingredient('<li itemprop="recipeIngredient"><a><span>Вода</span></a> — <span>1/3 стак.</span></li>')
    assert row["amount_min"] == 0.3333


def test_ingredient_without_amount_keeps_its_note():
    row = _single_ingredient('<li itemprop="recipeIngredient"><a><span>Соль</span></a> (на кончике ножа)</li>')
    assert row["amount_min"] is None
    assert row["note"] == "на кончике ножа"


def test_list_page_urls_use_the_site_pagination():
    assert list_page_url(1) == "https://www.povarenok.ru/recipes/kitchen/101/"
    assert list_page_url(2) == "https://www.povarenok.ru/recipes/kitchen/101/~2/"
    assert list_page_url(288) == "https://www.povarenok.ru/recipes/kitchen/101/~288/"


def test_collect_list_reads_pages_until_one_is_missing():
    card = _read("povarenok_list_card.html")
    pages = {
        list_page_url(1): card,
        list_page_url(2): card.replace("23856", "99999"),
        # page 3 is missing: fetch returns None
    }
    records = collect_list(lambda url: pages.get(url))
    assert [r["rid"] for r in records] == ["23856", "99999"]


def test_collect_list_stops_when_a_page_repeats():
    card = _read("povarenok_list_card.html")
    pages = {
        list_page_url(1): card,
        list_page_url(2): card,
        list_page_url(3): card.replace("23856", "99999"),
    }
    records = collect_list(lambda url: pages.get(url))
    assert [r["rid"] for r in records] == ["23856"]


def test_cache_export_reads_saved_pages(tmp_path):
    (tmp_path / "23856.html").write_text(_read("povarenok_recipe_23856_ingredients.html"), encoding="utf-8")
    (tmp_path / "99999.html").write_text("<html><body>no ingredients block</body></html>", encoding="utf-8")
    recipes, errors = load_cached_recipes(tmp_path)
    assert [r["rid"] for r in recipes] == ["23856"]
    assert recipes[0]["source_url"] == RECIPE_URL
    assert [e["rid"] for e in errors] == ["99999"]
