import json

import pytest

from glucoplan.food_budget.recipe_base import source_inputs


def _write(folder, name):
    (folder / name).write_text(json.dumps({"recipes": []}), encoding="utf-8")


def test_iamcook_is_used_when_its_file_exists(tmp_path):
    _write(tmp_path, "2026-12-09_russianfood_recipes.json")
    _write(tmp_path, "2026-12-11_povarenok_kitchen101_recipes.json")
    _write(tmp_path, "2026-12-12_iamcook_kazakhstan_recipes.json")
    sources = [name for name, _ in source_inputs(tmp_path)]
    assert sources == ["russianfood", "povarenok", "iamcook"]


def test_iamcook_is_optional(tmp_path):
    _write(tmp_path, "2026-12-09_russianfood_recipes.json")
    _write(tmp_path, "2026-12-11_povarenok_kitchen101_recipes.json")
    sources = [name for name, _ in source_inputs(tmp_path)]
    assert sources == ["russianfood", "povarenok"]


def test_missing_required_source_still_fails(tmp_path):
    _write(tmp_path, "2026-12-11_povarenok_kitchen101_recipes.json")
    with pytest.raises(FileNotFoundError):
        source_inputs(tmp_path)
