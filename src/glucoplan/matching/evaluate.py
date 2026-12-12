"""Evaluate the M6 baseline on the hand-labelled pairs.

Run from the repo root:
    python -m glucoplan.matching.evaluate --labels <labels.csv> --snapshot <wolt_snapshot.json>

--labels is the labelling sheet exported as CSV (W1-T3). --snapshot is a Wolt snapshot
written by wolt_scraper. Prints Accuracy@1 and Accuracy@5. Definition: fuzzy.py docstring.
"""

import argparse

from glucoplan.matching.catalogue import load_catalogue
from glucoplan.matching.fuzzy import accuracy_at_k, read_labelled_pairs


def evaluate(labels_path: str, snapshot_path: str, ks: tuple[int, ...] = (1, 5)) -> dict:
    labelled = read_labelled_pairs(labels_path)
    catalogue = load_catalogue(snapshot_path)
    ingredients = {ingredient for ingredient, _, label in labelled if label == 1}
    return {
        "labelled_pairs": len(labelled),
        "ingredients_with_positive": len(ingredients),
        "catalogue_size": len(catalogue),
        "accuracy": accuracy_at_k(labelled, catalogue, ks=ks),
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Evaluate the M6 fuzzy-match baseline.")
    parser.add_argument("--labels", required=True, help="labelling sheet exported as CSV")
    parser.add_argument("--snapshot", required=True, help="Wolt snapshot JSON")
    args = parser.parse_args(argv)

    result = evaluate(args.labels, args.snapshot)
    print(f"labelled pairs: {result['labelled_pairs']}")
    print(f"ingredients with a label-1 product: {result['ingredients_with_positive']}")
    print(f"catalogue products: {result['catalogue_size']}")
    for k, value in result["accuracy"].items():
        print(f"Accuracy@{k}: {value:.3f}")


if __name__ == "__main__":
    main()
