"""Objective scores for resolved editorial forecasts.

Pending and unscorable entries are excluded from every average. They are never
counted as correct. Multi-category Brier is the sum of squared errors against
the one-hot outcome (range 0 to 2). The log score is the natural log of the
probability assigned to the realized outcome.
"""

from __future__ import annotations

import math
from collections import Counter
from typing import Any, Sequence

LOG_EPS = 1e-15


def _probs(forecast: dict[str, Any]) -> dict[str, float]:
    out = {}
    for outcome in forecast["outcomes"]:
        pct = outcome.get("published_probability_pct")
        if pct is not None:
            out[outcome["outcome_id"]] = float(pct) / 100.0
        else:
            out[outcome["outcome_id"]] = float(outcome["probability"])
    return out


def brier_binary(p: float, occurred: bool) -> float:
    y = 1.0 if occurred else 0.0
    return (p - y) ** 2


def brier_mece(probs: dict[str, float], realized: str) -> float:
    if realized not in probs:
        raise ValueError(f"realized outcome {realized} is not in the forecast")
    return sum((p - (1.0 if oid == realized else 0.0)) ** 2 for oid, p in probs.items())


def log_score(p: float) -> float:
    return math.log(min(1.0, max(LOG_EPS, p)))


def uniform_probs(outcome_ids: Sequence[str]) -> dict[str, float]:
    n = len(outcome_ids)
    if n == 0:
        raise ValueError("no outcomes")
    p = 1.0 / n
    return {oid: p for oid in outcome_ids}


def climatology_probs(outcome_ids: Sequence[str], history: Sequence[str]) -> dict[str, Any]:
    """Empirical frequencies from previously resolved forecasts of the same outcome set.

    With no prior sample the baseline falls back to uniform and is labelled as such.
    """
    ids = list(outcome_ids)
    if not history:
        return {"kind": "uniform_fallback", "n_prior": 0, "probs": uniform_probs(ids)}
    counts = Counter(history)
    n = len(history)
    # Additive smoothing would be a modelling choice. Raw frequencies are reported,
    # with zeros clipped only inside the log score.
    probs = {oid: counts.get(oid, 0) / n for oid in ids}
    return {"kind": "climatology", "n_prior": n, "probs": probs}


def score_forecast(forecast: dict[str, Any], realized: str, history: Sequence[str] | None = None) -> dict[str, Any]:
    probs = _probs(forecast)
    ids = [o["outcome_id"] for o in forecast["outcomes"]]
    kind = forecast["forecast_kind"]
    if realized not in probs:
        raise ValueError(f"realized outcome {realized} is not published")
    if kind == "binary":
        # Binary Brier uses the probability of the designated positive outcome when
        # the forecast names one; otherwise it uses the realized outcome's own p
        # against a 0/1 indicator, which for a two-outcome MECE pair equals the
        # multi-category score divided by two. We report the multi-category form
        # for every forecast so binary and MECE stay comparable, and also the
        # classical binary Brier on the first listed outcome.
        positive = ids[0]
        p_pos = probs[positive]
        occurred = realized == positive
        classical = brier_binary(p_pos, occurred)
    else:
        classical = None
    multi = brier_mece(probs, realized)
    log_s = log_score(probs[realized])
    uniform = uniform_probs(ids)
    clim = climatology_probs(ids, history or [])
    return {
        "realized_outcome_id": realized,
        "brier_multicategory": multi,
        "brier_binary_first_outcome": classical,
        "log_score": log_s,
        "assigned_probability": probs[realized],
        "baseline_uniform": {
            "brier_multicategory": brier_mece(uniform, realized),
            "log_score": log_score(uniform[realized]),
        },
        "baseline_climatology": {
            "kind": clim["kind"],
            "n_prior": clim["n_prior"],
            "brier_multicategory": brier_mece(clim["probs"], realized),
            "log_score": log_score(clim["probs"].get(realized, 0.0)),
        },
        "counted_as_correct": False,
        "note": "A resolved forecast is scored. Correctness is not a binary hit rate.",
    }


def summarize(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """Average scores over resolved rows only. Empty input stays empty."""
    resolved = [r for r in rows if r.get("status") == "resolved" and r.get("scores")]
    pending = sum(1 for r in rows if r.get("status") == "pending")
    unscorable = sum(1 for r in rows if r.get("status") in {"unscorable", "legacy_unscorable", "flagged"})
    data_gap = sum(1 for r in rows if r.get("status") == "data_gap")
    n = len(resolved)
    if n == 0:
        return {
            "n_resolved": 0,
            "n_pending": pending,
            "n_unscorable": unscorable,
            "n_data_gap": data_gap,
            "brier_multicategory": None,
            "log_score": None,
            "baseline_uniform_brier": None,
            "baseline_climatology_brier": None,
            "note": "No resolved forecasts. Pending and unscorable entries are not scored and never count as correct.",
        }
    def avg(path: tuple[str, ...]) -> float:
        total = 0.0
        for row in resolved:
            cur: Any = row["scores"]
            for key in path:
                cur = cur[key]
            total += float(cur)
        return total / n
    return {
        "n_resolved": n,
        "n_pending": pending,
        "n_unscorable": unscorable,
        "n_data_gap": data_gap,
        "brier_multicategory": avg(("brier_multicategory",)),
        "log_score": avg(("log_score",)),
        "baseline_uniform_brier": avg(("baseline_uniform", "brier_multicategory")),
        "baseline_uniform_log_score": avg(("baseline_uniform", "log_score")),
        "baseline_climatology_brier": avg(("baseline_climatology", "brier_multicategory")),
        "note": "Averages use resolved forecasts only. Pending and unscorable entries never count as correct.",
    }
