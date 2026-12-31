"""Discrimination, calibration, and uncertainty metrics. Stdlib only."""

from __future__ import annotations

import math
import random
from typing import Sequence

from .protocol import BOOTSTRAP_BLOCK_DAYS, BOOTSTRAP_DRAWS, BOOTSTRAP_SEED, WILSON_Z


def wilson_interval(k: int, n: int, z: float = WILSON_Z) -> tuple[float, float] | None:
    if n <= 0:
        return None
    phat = k / n
    denom = 1 + z * z / n
    centre = (phat + z * z / (2 * n)) / denom
    half = z * math.sqrt(phat * (1 - phat) / n + z * z / (4 * n * n)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


def roc_auc(scores: Sequence[float], labels: Sequence[int]) -> float | None:
    pairs = [(s, y) for s, y in zip(scores, labels) if y in (0, 1)]
    pos = [s for s, y in pairs if y == 1]
    neg = [s for s, y in pairs if y == 0]
    if not pos or not neg:
        return None
    ranked = sorted(range(len(pairs)), key=lambda i: pairs[i][0])
    ranks = [0.0] * len(pairs)
    i = 0
    while i < len(ranked):
        j = i
        while j + 1 < len(ranked) and pairs[ranked[j + 1]][0] == pairs[ranked[i]][0]:
            j += 1
        avg = (i + j + 2) / 2.0  # 1-based average rank
        for k in range(i, j + 1):
            ranks[ranked[k]] = avg
        i = j + 1
    sum_pos = sum(ranks[i] for i, (_, y) in enumerate(pairs) if y == 1)
    n_pos, n_neg = len(pos), len(neg)
    return (sum_pos - n_pos * (n_pos + 1) / 2.0) / (n_pos * n_neg)


def average_precision(scores: Sequence[float], labels: Sequence[int]) -> float | None:
    """Average precision with tied scores scored as one block.

    Precision is updated only after every observation that shares a score has
    been included, so reordering identical score/label pairs cannot change AP.
    """
    pairs = [(s, y) for s, y in zip(scores, labels) if y in (0, 1)]
    n_pos = sum(y for _, y in pairs)
    if n_pos == 0 or not pairs:
        return None
    groups: dict[float, list[int]] = {}
    for score, label in pairs:
        groups.setdefault(score, []).append(label)
    hit = 0
    seen = 0
    total = 0.0
    for score in sorted(groups, reverse=True):
        block = groups[score]
        seen += len(block)
        new_hits = sum(block)
        hit += new_hits
        if new_hits:
            total += new_hits * (hit / seen)
    return total / n_pos


def brier_score(probs: Sequence[float], labels: Sequence[int]) -> float | None:
    pairs = [(p, y) for p, y in zip(probs, labels) if y in (0, 1)]
    if not pairs:
        return None
    return sum((p - y) ** 2 for p, y in pairs) / len(pairs)


def fit_logistic(scores: Sequence[float], labels: Sequence[int], steps: int = 40) -> tuple[float, float] | None:
    """Univariate logistic map from score/100 to probability. Development only."""
    xs = [s / 100.0 for s, y in zip(scores, labels) if y in (0, 1)]
    ys = [y for y in labels if y in (0, 1)]
    if len(xs) < 8 or sum(ys) == 0 or sum(ys) == len(ys):
        return None
    a, b = 0.0, 0.0
    for _ in range(steps):
        g0 = g1 = h00 = h01 = h11 = 0.0
        for x, y in zip(xs, ys):
            z = a + b * x
            p = 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, z))))
            w = p * (1.0 - p)
            g0 += p - y
            g1 += (p - y) * x
            h00 += w
            h01 += w * x
            h11 += w * x * x
        det = h00 * h11 - h01 * h01
        if abs(det) < 1e-12:
            break
        da = (h11 * g0 - h01 * g1) / det
        db = (-h01 * g0 + h00 * g1) / det
        a -= da
        b -= db
        if abs(da) + abs(db) < 1e-10:
            break
    return a, b


def apply_logistic(coef: tuple[float, float], score: float) -> float:
    a, b = coef
    z = a + b * (score / 100.0)
    return 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, z))))


def block_bootstrap_auc(
    scores: Sequence[float],
    labels: Sequence[int],
    block: int = BOOTSTRAP_BLOCK_DAYS,
    draws: int = BOOTSTRAP_DRAWS,
    seed: int = BOOTSTRAP_SEED,
) -> dict:
    n = len(scores)
    point = roc_auc(scores, labels)
    if n < block * 2 or point is None:
        return {"n": n, "auc": point, "ci95": None, "reason": "too few points or undefined AUC"}
    rng = random.Random(seed)
    estimates = []
    for _ in range(draws):
        idx = []
        while len(idx) < n:
            start = rng.randrange(0, n - block + 1)
            idx.extend(range(start, start + block))
        idx = idx[:n]
        auc = roc_auc([scores[i] for i in idx], [labels[i] for i in idx])
        if auc is not None:
            estimates.append(auc)
    if len(estimates) < draws * 0.8:
        return {"n": n, "auc": point, "ci95": None, "reason": "too many undefined bootstrap draws"}
    estimates.sort()
    return {
        "n": n,
        "auc": point,
        "ci95": [estimates[int(0.025 * len(estimates))], estimates[min(len(estimates) - 1, int(0.975 * len(estimates)))]],
        "block": block,
        "draws": draws,
    }


def permutation_auc(
    scores: Sequence[float],
    labels: Sequence[int],
    draws: int,
    seed: int,
) -> dict:
    point = roc_auc(scores, labels)
    if point is None:
        return {"auc": None, "p_ge": None, "draws": draws}
    rng = random.Random(seed)
    labels_list = list(labels)
    beat = 0
    kept = 0
    for _ in range(draws):
        shuffled = labels_list[:]
        rng.shuffle(shuffled)
        auc = roc_auc(scores, shuffled)
        if auc is None:
            continue
        kept += 1
        if auc >= point:
            beat += 1
    return {"auc": point, "p_ge": (beat + 1) / (kept + 1) if kept else None, "draws": kept}
