"""Reuse fixed prediction rankings for fast paired-bootstrap AP calculations."""
import numpy as np


def prepare_ap(labels, scores):
    """Sort predictions once and preserve equal-score threshold groups."""
    labels, scores = np.asarray(labels), np.asarray(scores)
    order = np.argsort(-scores, kind="stable")
    ends = np.r_[np.flatnonzero(np.diff(scores[order])), len(order) - 1]
    return order, labels[order], ends


def bootstrap_ap(prepared, counts):
    """Exact AP with integer bootstrap multiplicities; not trapezoidal AUC."""
    order, labels, ends = prepared
    weights = np.asarray(counts)[order]
    true_positive = np.cumsum(weights * labels)[ends]
    total = np.cumsum(weights)[ends]
    if true_positive[-1] == 0:
        return float("nan")
    precision = np.divide(true_positive, total, out=np.zeros_like(total, dtype=float), where=total > 0)
    recalled_positives = np.diff(np.r_[0, true_positive])
    return float(np.sum(recalled_positives * precision) / true_positive[-1])
