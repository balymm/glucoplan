import csv

import pytest

from glucoplan.optimizer.load_recipes import (
    build_recipes,
    load_nutrition,
    load_prices,
)

FLOUR = {"kcal": 366.0, "protein": 10.0, "fat": 1.0, "carbs": 77.0}
WATER = {"kcal": 0.0, "protein": 0.0, "fat": 0.0, "carbs": 0.0}


def row(name, grams, source="converted"):
    return {"name": name, "raw": name, "grams_min": grams, "grams_max": grams, "source": source}


def recipe(rid, rows, servings=1):
    return {"id": rid, "title": rid, "source": "test", "unresolved_share": 0.0,
            "source_url": f"https://example.test/{rid}", "servings": servings, "ingredients": rows}


def test_cost_and_macros_are_sums_per_dish_when_basis_is_dish():
    kept, rejected = build_recipes(
        [recipe("A", [row("Мука", 200)])],
        prices={"Мука": 0.5},
        nutrition={"Мука": FLOUR},
        basis="dish",
    )

    assert rejected == {k: 0 for k in rejected}
    assert len(kept) == 1
    assert kept[0]["cost_kzt"] == pytest.approx(100.0)
    assert kept[0]["kcal"] == pytest.approx(732.0)
    assert kept[0]["carbs_g"] == pytest.approx(154.0)


def test_portion_basis_divides_by_the_stated_servings():
    kept, rejected = build_recipes(
        [recipe("A", [row("Мука", 200)], servings=4)],
        prices={"Мука": 0.5},
        nutrition={"Мука": FLOUR},
    )

    assert rejected["no_servings"] == 0
    assert kept[0]["cost_kzt"] == pytest.approx(25.0)
    assert kept[0]["kcal"] == pytest.approx(183.0)
    assert kept[0]["servings"] == 4
    assert kept[0]["basis"] == "portion"


def test_portion_basis_rejects_a_recipe_without_servings():
    kept, rejected = build_recipes(
        [recipe("A", [row("Мука", 200)], servings=None)],
        prices={"Мука": 0.5},
        nutrition={"Мука": FLOUR},
    )

    assert kept == []
    assert rejected["no_servings"] == 1


def test_dish_basis_keeps_a_recipe_without_servings():
    kept, rejected = build_recipes(
        [recipe("A", [row("Мука", 200)], servings=None)],
        prices={"Мука": 0.5},
        nutrition={"Мука": FLOUR},
        basis="dish",
    )

    assert len(kept) == 1
    assert rejected["no_servings"] == 0


def test_unknown_basis_is_an_error():
    with pytest.raises(ValueError, match="basis"):
        build_recipes([], prices={}, nutrition={}, basis="gram")


def test_grams_range_uses_the_midpoint():
    rows = [{"name": "Мука", "raw": "", "grams_min": 100.0, "grams_max": 300.0, "source": "converted"}]
    kept, _ = build_recipes([recipe("A", rows)], prices={"Мука": 1.0}, nutrition={"Мука": FLOUR})

    assert kept[0]["cost_kzt"] == pytest.approx(200.0)


def test_to_taste_and_unresolved_rows_do_not_count():
    rows = [
        row("Мука", 200),
        row("Соль", 0, source="to_taste"),
        {"name": "Соль", "raw": "", "grams_min": None, "grams_max": None, "source": "unresolved"},
    ]
    kept, rejected = build_recipes([recipe("A", rows)], prices={"Мука": 0.5},
                                   nutrition={"Мука": FLOUR})

    assert len(kept) == 1
    assert kept[0]["cost_kzt"] == pytest.approx(100.0)
    assert rejected["price_share"] == 0


def test_recipe_with_too_much_unpriced_mass_is_rejected():
    rows = [row("Мука", 100), row("Вода", 300)]  # water has nutrition but no price
    kept, rejected = build_recipes([recipe("A", rows)], prices={"Мука": 0.5},
                                   nutrition={"Мука": FLOUR, "Вода": WATER})

    assert kept == []
    assert rejected["price_share"] == 1


def test_unit_error_row_rejects_the_recipe_on_a_dish_basis():
    rows = [row("Мука", 500000)]  # "500 кг" read as grams
    kept, rejected = build_recipes([recipe("A", rows)], prices={"Мука": 0.5},
                                   nutrition={"Мука": FLOUR}, basis="dish")

    assert kept == []
    assert rejected["row_too_heavy"] == 1


def test_portion_basis_rejects_implausible_grams_per_portion():
    rows = [row("Мука", 500000)]  # "500 кг" for 6 portions: about 83 kg each
    kept, rejected = build_recipes([recipe("A", rows, servings=6)], prices={"Мука": 0.5},
                                   nutrition={"Мука": FLOUR})

    assert kept == []
    assert rejected["portion_too_heavy"] == 1


def test_portion_basis_keeps_a_big_batch_with_a_heavy_row():
    rows = [row("Мука", 3000)]  # 3 kg of flour for 20 portions: 150 g each
    kept, rejected = build_recipes([recipe("A", rows, servings=20)], prices={"Мука": 0.5},
                                   nutrition={"Мука": FLOUR})

    assert rejected["row_too_heavy"] == 0
    assert rejected["portion_too_heavy"] == 0
    assert len(kept) == 1
    assert kept[0]["cost_kzt"] == pytest.approx(75.0)


def test_dish_under_100_kcal_is_rejected():
    rows = [row("Мука", 10), row("Вода", 1000)]  # 36.6 kcal in total
    kept, rejected = build_recipes([recipe("A", rows)], prices={"Мука": 0.5, "Вода": 0.0},
                                   nutrition={"Мука": FLOUR, "Вода": WATER})

    assert kept == []
    assert rejected["kcal_too_low"] == 1


def test_portion_under_100_kcal_is_rejected_even_if_the_dish_is_not():
    rows = [row("Мука", 500)]  # 1830 kcal in total, 366 per portion at 5 servings, 183 at 10
    kept, rejected = build_recipes([recipe("A", rows, servings=10)], prices={"Мука": 0.5},
                                   nutrition={"Мука": FLOUR})
    assert len(kept) == 1
    kept, rejected = build_recipes([recipe("B", [row("Мука", 100)], servings=10)], prices={"Мука": 0.5},
                                   nutrition={"Мука": FLOUR})
    assert kept == []
    assert rejected["kcal_too_low"] == 1


def test_load_prices_skips_unpriced_rows(tmp_path):
    path = tmp_path / "prices.csv"
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["ингредиент", "товар_wolt", "цена_за_г_kzt", "источник"])
        w.writerow(["Мука", "Мука 2кг", "0.4375", "да"])
        w.writerow(["Сода", "", "", "нет"])

    assert load_prices(path) == {"Мука": pytest.approx(0.4375)}


def test_load_nutrition_reads_per_100_g(tmp_path):
    path = tmp_path / "nutrition.csv"
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["№", "ингредиент", "USDA", "fdcId", "ккал_100г", "белок_100г",
                    "жир_100г", "углеводы_100г", "примечание", "да_нет"])
        w.writerow(["1", "Мука", "Flour", "1", "366", "10.9", "1.5", "77.3", "USDA", "да"])

    assert load_nutrition(path)["Мука"] == {"kcal": 366.0, "protein": 10.9,
                                            "fat": 1.5, "carbs": 77.3}
