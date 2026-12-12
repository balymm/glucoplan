import json

import pytest

from glucoplan.matching.evaluate import evaluate, main


@pytest.fixture
def files(tmp_path):
    snapshot = tmp_path / "snapshot.json"
    snapshot.write_text(
        json.dumps(
            {
                "date": "2026-12-09",
                "products": [
                    {"item_id": "p1", "name": "Соль йодированная 1кг"},
                    {"item_id": "p2", "name": "Сахар белый 1кг"},
                    {"item_id": "p3", "name": "Лук репчатый 1кг"},
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    labels = tmp_path / "labels.csv"
    labels.write_text(
        "№,блок,ингредиент,метка (1 или 0),комментарий,id товара\n"
        "1,1,соль,1,,p1\n"
        "2,1,сахар,1,,p2\n"
        "3,1,сахар,0,,p1\n"
        "4,2,лук,1,,p9\n"
        "5,2,лук,,,p3\n",
        encoding="utf-8",
    )
    return str(labels), str(snapshot)


def test_evaluate_counts_pairs_and_ingredients(files):
    labels, snapshot = files
    result = evaluate(labels, snapshot)
    assert result["labelled_pairs"] == 4  # the row with an empty label is skipped
    assert result["ingredients_with_positive"] == 3  # соль, сахар, лук
    assert result["catalogue_size"] == 3


def test_evaluate_accuracy_misses_product_outside_catalogue(files):
    labels, snapshot = files
    accuracy = evaluate(labels, snapshot)["accuracy"]
    # соль и сахар находятся на первом месте, лук ссылается на несуществующий товар p9
    assert accuracy[1] == pytest.approx(2 / 3)
    assert accuracy[5] == pytest.approx(2 / 3)


def test_main_prints_report(files, capsys):
    labels, snapshot = files
    main(["--labels", labels, "--snapshot", snapshot])
    out = capsys.readouterr().out
    assert "labelled pairs: 4" in out
    assert "Accuracy@1: 0.667" in out
    assert "Accuracy@5: 0.667" in out
