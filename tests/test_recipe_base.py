import json

from glucoplan.food_budget.recipe_base import build_base, build_recipe, convert_row


def _row(name, low=None, high=None, unit=None):
    return {"name": name, "raw": name, "amount_min": low, "amount_max": high, "unit": unit}


def test_grams_are_used_as_stated():
    row = convert_row(_row("Мука пшеничная", 400, 450, "g"))
    assert (row["grams_min"], row["grams_max"], row["source"]) == (400, 450, "stated")


def test_cups_of_flour_use_cup_volume_and_density():
    row = convert_row(_row("Мука пшеничная", 2, 3, "cup"))
    assert row["source"] == "converted"
    assert row["grams_min"] == round(2 * 225 * 0.58, 1)
    assert row["grams_max"] == round(3 * 225 * 0.58, 1)


def test_teaspoon_of_salt_is_six_grams():
    row = convert_row(_row("Соль", 1, 1, "tsp"))
    assert (row["grams_min"], row["source"]) == (6.0, "converted")


def test_salt_without_amount_is_to_taste():
    row = convert_row(_row("Соль", None, None, None))
    assert (row["grams_min"], row["source"]) == (0.0, "to_taste")


def test_milk_in_ml_uses_milk_density():
    row = convert_row(_row("Молоко", 250, 250, "ml"))
    assert row["grams_min"] == round(250 * 1.03, 1)


def test_egg_piece_has_typical_weight():
    row = convert_row(_row("Яйцо куриное", 1, 1, "pcs"))
    assert (row["grams_min"], row["source"]) == (50.0, "converted")


def test_onion_without_amount_is_assumed_one_piece():
    row = convert_row(_row("Лук репчатый", None, None, None))
    assert (row["grams_min"], row["source"]) == (100.0, "assumed")


def test_unknown_volume_stays_unresolved():
    row = convert_row(_row("Ванилин", 1, 1, "tsp"))
    assert (row["grams_min"], row["source"]) == (None, "unresolved")


def test_raw_unit_stays_unresolved():
    row = convert_row(_row("Кислота лимонная", 1, 1, "raw"))
    assert row["source"] == "unresolved"


def _recipe(rows):
    return {"rid": "1", "title": "Тест", "source_url": "https://example.test/1/", "ingredients": rows}


def test_recipe_with_one_unresolved_row_of_six_is_kept():
    rows = [_row("Мука пшеничная", 200, 200, "g")] * 5 + [_row("Кислота лимонная", 1, 1, "raw")]
    built, reason = build_recipe(_recipe(rows), "povarenok")
    assert reason == "kept"
    assert built["id"] == "povarenok:1"
    assert built["unresolved_share"] == round(1 / 6, 3)


def test_recipe_with_two_unresolved_rows_of_five_is_dropped():
    rows = [_row("Мука пшеничная", 200, 200, "g")] * 3 + [_row("Кислота лимонная", 1, 1, "raw")] * 2
    built, reason = build_recipe(_recipe(rows), "povarenok")
    assert built is None
    assert reason == "too_many_unresolved"


def test_recipe_without_ingredients_is_dropped():
    built, reason = build_recipe(_recipe([]), "russianfood")
    assert (built, reason) == (None, "no_ingredients")


def test_build_base_counts_each_recipe_once(tmp_path):
    payload = {"recipes": [
        {"rid": "1", "title": "Хорошая", "source_url": "u1", "ingredients": [_row("Мука пшеничная", 200, 200, "g")]},
        {"rid": "2", "title": "Плохая", "source_url": "u2", "ingredients": [_row("Кислота лимонная", 1, 1, "raw")]},
    ]}
    path = tmp_path / "input.json"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    base = build_base([("povarenok", path)])
    assert base["counts"]["povarenok"] == {"total": 2, "kept": 1, "too_many_unresolved": 1, "no_ingredients": 0}
    assert len(base["recipes"]) == 1


def test_yo_letter_does_not_hide_to_taste():
    row = convert_row(_row("Перец чёрный", None, None, None))
    assert (row["grams_min"], row["source"]) == (0.0, "to_taste")


def test_teaspoon_of_baking_soda_has_a_density():
    row = convert_row(_row("Сода", 1, 1, "tsp"))
    assert (row["grams_min"], row["source"]) == (5.0, "converted")


def test_garlic_pieces_are_converted():
    row = convert_row(_row("Чеснок", 2, 2, "pcs"))
    assert (row["grams_min"], row["source"]) == (10.0, "converted")
