import json

import pytest

from glucoplan.matching.catalogue import load_catalogue


def _write_snapshot(path, products):
    path.write_text(
        json.dumps({"date": "2026-12-09", "products": products}, ensure_ascii=False),
        encoding="utf-8",
    )


def test_load_catalogue_returns_id_and_name_in_order(tmp_path):
    path = tmp_path / "snapshot.json"
    _write_snapshot(
        path,
        [
            {"item_id": "b2", "name": "Лимон 2шт", "description": "длинный текст"},
            {"item_id": "a1", "name": "Укроп, 100г", "description": "ещё текст"},
        ],
    )
    assert load_catalogue(str(path)) == [("b2", "Лимон 2шт"), ("a1", "Укроп, 100г")]


def test_load_catalogue_rejects_duplicate_item_ids(tmp_path):
    path = tmp_path / "snapshot.json"
    _write_snapshot(
        path,
        [
            {"item_id": "x", "name": "Соль"},
            {"item_id": "x", "name": "Соль йодированная"},
        ],
    )
    with pytest.raises(ValueError, match="duplicate item_id"):
        load_catalogue(str(path))


def test_load_catalogue_empty_snapshot(tmp_path):
    path = tmp_path / "snapshot.json"
    _write_snapshot(path, [])
    assert load_catalogue(str(path)) == []
