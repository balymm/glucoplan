import pytest

from glucoplan.matching.fuzzy import (
    accuracy_at_k,
    normalize,
    rank_products,
    read_labelled_pairs,
    similarity,
)

CATALOGUE = [
    ("p1", "сахар белый"),
    ("p2", "сахар коричневый 500г"),
    ("p3", "мука пшеничная"),
    ("p4", "соль морская"),
    ("p5", "масло растительное"),
    ("p6", "вода минеральная"),
]


def test_normalize_lowercases_and_maps_yo():
    assert normalize("  Чернослив  ") == "чернослив"
    assert normalize("Ёлка") == "елка"


def test_normalize_turns_punctuation_into_spaces():
    assert normalize("Какао-порошок, 100Гр") == "какао порошок 100гр"


def test_similarity_identical_names_score_one():
    assert similarity("лук зеленый", "Лук зеленый") == pytest.approx(1.0)


def test_similarity_empty_name_scores_zero():
    assert similarity("", "сахар") == 0.0
    assert similarity("сахар", "   ") == 0.0


def test_similarity_prefers_product_containing_ingredient_words():
    close = similarity("лук зеленый", "Лук зеленый, 100г")
    far = similarity("лук зеленый", "Лук Порей, 100Гр")
    assert close > far


def test_rank_products_is_sorted_and_breaks_ties_by_id():
    ranked = rank_products("сахар", [("b", "сахар"), ("a", "сахар"), ("c", "соль")])
    assert [pid for pid, _, _ in ranked] == ["a", "b", "c"]
    scores = [score for _, _, score in ranked]
    assert scores == sorted(scores, reverse=True)


def test_accuracy_counts_only_ingredients_with_a_positive_label():
    labelled = [
        ("сахар коричневый", "p2", 1),
        ("сахар коричневый", "p1", 0),
        ("соль", "p4", 1),
        ("вода", "p5", 0),
    ]
    result = accuracy_at_k(labelled, CATALOGUE, ks=(1, 5))
    # "вода" has no label-1 pair, so the denominator is 2 (сахар коричневый, соль)
    assert result[1] == pytest.approx(1.0)
    assert result[5] == pytest.approx(1.0)


def test_labelled_product_missing_from_catalogue_is_a_miss():
    labelled = [
        ("сахар коричневый", "p2", 1),
        ("мука пшеничная", "missing-id", 1),
    ]
    result = accuracy_at_k(labelled, CATALOGUE, ks=(1, 5))
    assert result[1] == pytest.approx(0.5)
    assert result[5] == pytest.approx(0.5)


def test_accuracy_at_5_is_never_below_accuracy_at_1():
    labelled = [
        ("сахар коричневый", "p1", 1),
        ("соль", "p4", 1),
        ("мука пшеничная", "p3", 1),
        ("масло", "p5", 1),
    ]
    result = accuracy_at_k(labelled, CATALOGUE, ks=(1, 5))
    assert result[5] >= result[1]


def test_accuracy_is_zero_when_there_are_no_positives():
    assert accuracy_at_k([("соль", "p4", 0)], CATALOGUE) == {1: 0.0, 5: 0.0}


def test_read_labelled_pairs_skips_empty_and_reads_labels(tmp_path):
    path = tmp_path / "pairs.csv"
    path.write_text(
        "№,блок,ингредиент,метка (1 или 0),комментарий,id товара\n"
        "1,1,соль,1,,p4\n"
        "2,1,сахар,,,p1\n"
        "3,2,рис,0,если плов,p2\n",
        encoding="utf-8",
    )
    assert read_labelled_pairs(str(path)) == [
        ("соль", "p4", 1),
        ("рис", "p2", 0),
    ]


def test_read_labelled_pairs_accepts_float_labels_from_sheet_export(tmp_path):
    path = tmp_path / "pairs.csv"
    path.write_text(
        "ингредиент,метка (1 или 0),id товара\n"
        "соль,1.0,p4\n"
        "рис,0.0,p2\n",
        encoding="utf-8",
    )
    assert read_labelled_pairs(str(path)) == [("соль", "p4", 1), ("рис", "p2", 0)]


def test_read_labelled_pairs_rejects_other_labels(tmp_path):
    path = tmp_path / "pairs.csv"
    path.write_text(
        "блок,ингредиент,метка (1 или 0),id товара\n1,соль,да,p4\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError):
        read_labelled_pairs(str(path))
