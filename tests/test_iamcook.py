from pathlib import Path

import pytest
import requests

from glucoplan.food_budget import iamcook_fetch as fetch
from glucoplan.food_budget.iamcook import (
    parse_recipe_html,
    parse_section_html,
    recipe_url,
    section_url,
    trim_recipe_html,
)
from glucoplan.food_budget.recipes_fetch import SiteBlockedError

FIXTURES = Path(__file__).parent / "fixtures"
RECIPE_URL = "https://www.iamcook.ru/showrecipe/8294"


def _read(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def _recipe() -> dict:
    return parse_recipe_html(_read("iamcook_recipe_8294_ingredients.html"), rid="8294", source_url=RECIPE_URL)


def _row(p_html: str) -> dict:
    html = (
        '<html><body><h1>Тест</h1><div class="ingredients"><div class="ilist"><div>'
        + "<p>" + p_html + "</p>"
        + "</div></div></div></body></html>"
    )
    return parse_recipe_html(html, rid="1", source_url=RECIPE_URL)["ingredients"][0]


class FakeResponse:
    def __init__(self, status_code: int, content: bytes = b""):
        self.status_code = status_code
        self.content = content

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code))


class FakeSession:
    """Returns the queued responses in order; an exception in the queue is raised."""

    def __init__(self, queue):
        self.queue = list(queue)
        self.calls: list[str] = []

    def get(self, url, timeout):
        self.calls.append(url)
        item = self.queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


# Section page

def test_section_lists_recipe_cards_and_skips_ads():
    records = parse_section_html(_read("iamcook_section_cards.html"))
    assert [record["rid"] for record in records] == ["8294", "10244", "39692"]
    assert records[0]["title"] == "Баурсаки на кефире"
    assert records[0]["source_url"] == RECIPE_URL
    assert all(record["title"] != "Реклама" for record in records)


def test_section_and_recipe_urls():
    assert section_url() == "https://www.iamcook.ru/country/kazakhstan"
    assert recipe_url("8294") == RECIPE_URL


# Recipe page

def test_recipe_title_and_ingredient_count():
    recipe = _recipe()
    assert recipe["title"] == "Баурсаки на кефире"
    assert len(recipe["ingredients"]) == 8


def test_recipe_amounts_keep_the_units_as_written():
    rows = {row["name"]: row for row in _recipe()["ingredients"]}
    assert (rows["Кефир"]["amount_min"], rows["Кефир"]["unit"]) == (2.0, "cup")
    flour = rows["Мука пшеничная"]
    assert (flour["amount_min"], flour["amount_max"], flour["unit"]) == (500.0, 700.0, "g")
    assert flour["note"] == "сколько возьмёт"
    assert (rows["Сода"]["amount_min"], rows["Сода"]["unit"]) == (1.0, "tsp")
    assert rows["Яйцо"]["unit"] == "pcs"
    assert (rows["Соль"]["amount_min"], rows["Соль"]["unit"]) == (0.5, "tsp")
    assert rows["Сахар"]["unit"] == "tbsp"
    oil = rows["Масло растительное"]
    assert (oil["amount_min"], oil["unit"], oil["note"]) == (2.0, "tbsp", "+500 г")


def test_recipe_without_group_labels_is_one_main_section():
    assert {row["section"] for row in _recipe()["ingredients"]} == {"main"}


def test_group_labels_set_the_section_and_the_heading_is_skipped():
    html = (
        '<html><body><h1>Тест</h1><div class="ingredients">'
        "Ингредиенты:"
        "<strong>Для теста:</strong><p>Мука - 200 г</p>"
        "Для основы:<p>Говядина – 300-350 г</p>"
        "</div></body></html>"
    )
    rows = parse_recipe_html(html, rid="1", source_url=RECIPE_URL)["ingredients"]
    assert [(row["section"], row["name"]) for row in rows] == [("Для теста", "Мука"), ("Для основы", "Говядина")]


@pytest.mark.parametrize(
    "p_html, name, amount, unit, note",
    [
        ("Мука&nbsp;- 500&nbsp;г", "Мука", 500.0, "g", None),
        ("Мука – около 200 г", "Мука", 200.0, "g", "около"),
        ("Сазан - 1 шт. на 2 кг", "Сазан", 1.0, "pcs", "на 2 кг"),
        ("Мука пшеничная – 3,5 стакана + подпыл", "Мука пшеничная", 3.5, "cup", "+ подпыл"),
        ("Мука пшеничная - 320 г +-", "Мука пшеничная", 320.0, "g", "+-"),
        ("Вода - 1,8 л", "Вода", 1800.0, "ml", None),
        ("Кефир 2,5% + вода - 200 мл", "Кефир 2,5% + вода", 200.0, "ml", None),
        ("Пищевая сода – 1/3 ч.л.", "Пищевая сода", 1 / 3, "tsp", None),
        ("Конина тушеная - 1 банка (325 г)", "Конина тушеная", 1.0, "raw", "325 г; банка"),
        ("Соль - 1 щепотка по вкусу", "Соль", None, None, "1 щепотка по вкусу"),
        ("Соль - по вкусу", "Соль", None, None, "по вкусу"),
        ("Масло - для жарки", "Масло", None, None, "для жарки"),
    ],
)
def test_ingredient_line_variants(p_html, name, amount, unit, note):
    row = _row(p_html)
    assert row["name"] == name
    if amount is None:
        assert row["amount_min"] is None
    else:
        assert row["amount_min"] == pytest.approx(amount, abs=1e-4)
        assert row["amount_max"] == pytest.approx(amount, abs=1e-4)
    assert row["unit"] == unit
    assert row["note"] == note


# Trimming: only the title and the ingredient block reach the cache

def test_trim_keeps_title_and_ingredients_only():
    raw = _read("iamcook_recipe_8294_ingredients.html")
    trimmed = trim_recipe_html(raw)
    for dropped in ("ШАГ_НЕ", "ОТЗЫВ_НЕ", "ОПИСАНИЕ_НЕ", "кКал", "<img", "photo", "ilparams", "commentslist"):
        assert dropped not in trimmed
    assert "Баурсаки на кефире" in trimmed
    assert "Масло растительное" in trimmed


def test_trimmed_page_gives_the_same_record_as_the_full_page():
    raw = _read("iamcook_recipe_8294_ingredients.html")
    assert parse_recipe_html(trim_recipe_html(raw), rid="8294", source_url=RECIPE_URL) == _recipe()


def test_trim_without_ingredients_block_fails():
    with pytest.raises(ValueError):
        trim_recipe_html("<html><body><h1>Тест</h1></body></html>")


def test_recipe_without_ingredient_lines_fails():
    html = '<html><body><h1>Тест</h1><div class="ingredients"></div></body></html>'
    with pytest.raises(ValueError):
        parse_recipe_html(html, rid="1", source_url=RECIPE_URL)


# Network rules: delay, retries, 403 stop, 404

def test_403_stops_the_run():
    session = FakeSession([FakeResponse(403)])
    with pytest.raises(SiteBlockedError):
        fetch.get_page(session, RECIPE_URL)


def test_404_gives_none():
    session = FakeSession([FakeResponse(404)])
    assert fetch.get_page(session, RECIPE_URL) is None


def test_connection_drop_is_retried_after_a_wait(monkeypatch):
    waits: list[float] = []
    monkeypatch.setattr(fetch.time, "sleep", waits.append)
    session = FakeSession([requests.ConnectionError("reset"), FakeResponse(200, "ок".encode("utf-8"))])
    assert fetch.get_page(session, RECIPE_URL) == "ок"
    assert waits == [fetch.RETRY_WAITS[0]]


def test_every_request_is_followed_by_a_three_second_delay(monkeypatch):
    waits: list[float] = []
    monkeypatch.setattr(fetch.time, "sleep", waits.append)
    monkeypatch.setattr(fetch, "get_page", lambda session, url: "page")
    assert fetch.polite_get(None, RECIPE_URL) == "page"
    assert waits == [3.0]


# Collection with the cache

def test_section_fetch_reads_the_cards():
    records = fetch.fetch_section(lambda url: _read("iamcook_section_cards.html"))
    assert len(records) == 3


def test_fetch_recipes_caches_the_trimmed_page_and_reuses_it(tmp_path):
    records = [{"rid": "8294", "title": "Баурсаки на кефире", "source_url": RECIPE_URL}]
    raw = _read("iamcook_recipe_8294_ingredients.html")

    recipes, errors = fetch.fetch_recipes(lambda url: raw, records, raw_dir=tmp_path)
    assert errors == []
    assert len(recipes) == 1
    cached = (tmp_path / "8294.html").read_text(encoding="utf-8")
    assert "ШАГ_НЕ" not in cached

    def no_network(url):
        raise AssertionError("the cache should be used, not the network")

    recipes, errors = fetch.fetch_recipes(no_network, records, raw_dir=tmp_path)
    assert errors == []
    assert recipes[0]["title"] == "Баурсаки на кефире"


def test_missing_recipe_page_is_an_error_not_a_crash(tmp_path):
    records = [{"rid": "8294", "title": "Баурсаки на кефире", "source_url": RECIPE_URL}]
    recipes, errors = fetch.fetch_recipes(lambda url: None, records, raw_dir=tmp_path)
    assert recipes == []
    assert errors == [{"rid": "8294", "error": "404"}]


def test_cache_only_export_needs_no_network(tmp_path):
    (tmp_path / "8294.html").write_text(trim_recipe_html(_read("iamcook_recipe_8294_ingredients.html")), encoding="utf-8")
    recipes, errors = fetch.load_cached_recipes(tmp_path)
    assert errors == []
    assert [recipe["rid"] for recipe in recipes] == ["8294"]
    assert recipes[0]["source_url"] == recipe_url("8294")


def test_output_file_name_and_fields(tmp_path):
    path = fetch.write_output([_recipe()], [], out_dir=tmp_path)
    assert path.name.endswith("_iamcook_kazakhstan_recipes.json")
    assert "iamcook" in path.name
    import json

    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["source"] == "iamcook.ru"
    assert payload["recipe_count"] == 1
    assert payload["recipes"][0]["source_url"] == RECIPE_URL
