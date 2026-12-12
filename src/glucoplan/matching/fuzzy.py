"""M6 baseline: fuzzy match of recipe ingredients to store products.

Standard library only (difflib). A product's score for an ingredient is the mean of
a character-level similarity and the share of ingredient words found in the product name.

Accuracy@k is measured on the hand-labelled pairs (W1-T3). An ingredient counts only
if at least one of its pairs is labelled 1. It is a hit at k if one of its labelled-1
products is among the top k catalogue matches. Products labelled 0 are never scored as
errors. The metric is a draft until the team agrees on it.
"""

import csv
import re
from collections import defaultdict
from difflib import SequenceMatcher

INGREDIENT_COL = "ингредиент"
PRODUCT_ID_COL = "id товара"
LABEL_COL = "метка (1 или 0)"

_NON_WORD = re.compile(r"[^а-яa-z0-9 ]+")
_SPACES = re.compile(r"\s+")


def normalize(name: str) -> str:
    """Lowercase, ё to е, punctuation to spaces, single spaces."""
    text = name.lower().replace("ё", "е")
    text = _NON_WORD.sub(" ", text)
    return _SPACES.sub(" ", text).strip()


def similarity(ingredient: str, product: str) -> float:
    """Score in [0, 1]: mean of character similarity and ingredient word overlap."""
    a = normalize(ingredient)
    b = normalize(product)
    if not a or not b:
        return 0.0
    char_sim = SequenceMatcher(None, a, b).ratio()
    a_words = set(a.split())
    word_overlap = len(a_words & set(b.split())) / len(a_words)
    return 0.5 * char_sim + 0.5 * word_overlap


def rank_products(ingredient: str, catalogue: list[tuple[str, str]]) -> list[tuple[str, str, float]]:
    """Catalogue is a list of (product_id, product_name).

    Returns (product_id, product_name, score), best first. Ties are broken by product_id.
    """
    scored = [(similarity(ingredient, name), pid, name) for pid, name in catalogue]
    scored.sort(key=lambda row: (-row[0], row[1]))
    return [(pid, name, score) for score, pid, name in scored]


def accuracy_at_k(
    labelled: list[tuple[str, str, int]],
    catalogue: list[tuple[str, str]],
    ks: tuple[int, ...] = (1, 5),
) -> dict[int, float]:
    """labelled is a list of (ingredient, product_id, label), label 1 or 0.

    Ingredients with no label-1 pair are left out of the denominator. A labelled product
    missing from the catalogue (for example a broken id) can never be a hit.
    """
    positives: dict[str, set[str]] = defaultdict(set)
    for ingredient, product_id, label in labelled:
        if label == 1:
            positives[ingredient].add(product_id)

    hits = {k: 0 for k in ks}
    for ingredient, good in positives.items():
        ranked = [pid for pid, _, _ in rank_products(ingredient, catalogue)]
        for k in ks:
            if good & set(ranked[:k]):
                hits[k] += 1

    total = len(positives)
    return {k: (hits[k] / total if total else 0.0) for k in ks}


def read_labelled_pairs(path: str) -> list[tuple[str, str, int]]:
    """Read the labelling sheet exported as CSV. Rows with an empty label are skipped."""
    pairs = []
    with open(path, encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            raw = (row.get(LABEL_COL) or "").strip()
            if not raw:
                continue
            if raw not in ("0", "1", "0.0", "1.0"):
                raise ValueError(f"label must be 0 or 1, got {raw!r} for {row.get(INGREDIENT_COL)!r}")
            pairs.append((row[INGREDIENT_COL].strip(), row[PRODUCT_ID_COL].strip(), int(float(raw))))
    return pairs
