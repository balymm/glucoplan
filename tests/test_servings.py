from glucoplan.food_budget.servings import enrich, parse_servings

POVARENOK = (
    "<html><body><h1>Маффины</h1><p>Время приготовления: <b>40 минут</b></p>"
    "<p><span>Количество порций:</span> <b>3</b></p></body></html>"
)


def test_povarenok_portion_count_is_read_through_the_tags():
    assert parse_servings(POVARENOK, "povarenok") == 3


def test_iamcook_portion_count_in_a_sentence():
    html = "<p>Получается 4 порции лагмана.</p>"
    assert parse_servings(html, "iamcook") == 4


def test_russianfood_portion_count():
    assert parse_servings("<p>Выход: 8 порций</p>", "russianfood") == 8


def test_per_portion_wording_without_a_count_gives_none():
    html = "<p>Кусочки по одному куску на порцию вместе с косточкой.</p>"
    assert parse_servings(html, "russianfood") is None


def test_implausible_counts_give_none():
    assert parse_servings("<p>Количество порций: 0</p>", "povarenok") is None
    assert parse_servings("<p>Количество порций: 500</p>", "povarenok") is None


def test_enrich_reads_the_cached_page_and_keeps_other_fields(tmp_path):
    (tmp_path / "185112.html").write_text(POVARENOK, encoding="utf-8")
    records = [{"rid": "185112", "title": "Маффины", "source_url": "u", "ingredients": []},
               {"rid": "999", "title": "нет страницы", "source_url": "u", "ingredients": []}]

    out = enrich(records, tmp_path, "povarenok")

    assert out[0]["servings"] == 3
    assert out[0]["title"] == "Маффины"
    assert out[1]["servings"] is None
