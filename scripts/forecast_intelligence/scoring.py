"""G (scoring). Brier scores, calibration, price and timing error, and sample-size discipline."""

from __future__ import annotations

import math
from collections import defaultdict
from typing import Any, Iterable, Sequence

MIN_RESOLVED_FOR_CALIBRATION = 50
MIN_INDEPENDENT_BATCHES = 20
BINS = 10


def brier(p: float, outcome: int) -> float:
    if not 0.0 <= p <= 1.0:
        raise ValueError("probability outside [0, 1]")
    if outcome not in (0, 1):
        raise ValueError("outcome must be 0 or 1")
    return (p - outcome) ** 2


def log_loss(p: float, outcome: int, eps: float = 1e-6) -> float:
    p = min(1 - eps, max(eps, p))
    return -math.log(p if outcome else 1 - p)


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float] | None:
    if n == 0:
        return None
    phat = k / n
    denom = 1 + z * z / n
    centre = (phat + z * z / (2 * n)) / denom
    half = z * math.sqrt(phat * (1 - phat) / n + z * z / (4 * n * n)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


def calibration_bins(pairs: Sequence[tuple[float, int]], bins: int = BINS) -> list[dict[str, Any]]:
    out = []
    for b in range(bins):
        lo, hi = b / bins, (b + 1) / bins
        inside = [(p, o) for p, o in pairs if (lo <= p < hi) or (b == bins - 1 and p == 1.0)]
        n = len(inside)
        k = sum(o for _, o in inside)
        ci = wilson(k, n)
        out.append({"bin": [lo, hi], "n": n, "mean_p": sum(p for p, _ in inside) / n if n else None,
                    "observed": k / n if n else None, "ci95": list(ci) if ci else None})
    return out


def summarize_binary(pairs: Sequence[tuple[float, int]], reference: Sequence[float] | None = None) -> dict[str, Any]:
    n = len(pairs)
    if n == 0:
        return {"n": 0, "brier": None, "log_loss": None, "base_rate": None, "mean_p": None, "brier_skill": None}
    b = sum(brier(p, o) for p, o in pairs) / n
    out = {
        "n": n,
        "brier": b,
        "log_loss": sum(log_loss(p, o) for p, o in pairs) / n,
        "base_rate": sum(o for _, o in pairs) / n,
        "mean_p": sum(p for p, _ in pairs) / n,
    }
    if reference is not None and len(reference) == n:
        ref = sum(brier(r, o) for r, (_, o) in zip(reference, pairs)) / n
        out["reference_brier"] = ref
        out["brier_skill"] = 1 - b / ref if ref > 0 else None
    else:
        out["brier_skill"] = None
    return out


def nonoverlapping_batches(rows: Sequence[dict[str, Any]]) -> int:
    """Conservative count of disjoint full forecast windows, pooled across assets.

    Greedy earliest-finish interval scheduling maximizes the number of disjoint
    batch windows. Disjoint windows are not proof of statistical independence.
    Missing window metadata cannot contribute to the count.
    """
    from datetime import date
    groups: dict[str, list[tuple[date, date]]] = defaultdict(list)
    invalid = set()
    for row in rows:
        batch = row.get("batch_id")
        if not batch:
            continue
        try:
            start = date.fromisoformat(row["window_start"])
            end = date.fromisoformat(row["window_end"])
            if end < start:
                raise ValueError("reversed window")
        except (KeyError, TypeError, ValueError):
            invalid.add(batch)
            continue
        groups[batch].append((start, end))
    windows = [(min(a for a, _ in w), max(b for _, b in w))
               for batch, w in groups.items() if batch not in invalid]
    last = None
    count = 0
    for start, end in sorted(windows, key=lambda w: (w[1], w[0])):
        if last is None or start > last:
            count += 1
            last = end
    return count


def calibration_status(n_resolved: int, n_batches: int, n_disjoint: int = 0) -> dict[str, Any]:
    eligible = n_resolved >= MIN_RESOLVED_FOR_CALIBRATION and n_disjoint >= MIN_INDEPENDENT_BATCHES
    return {
        "calibration_claim_allowed": False,
        "sample_threshold_met": eligible,
        "n_resolved": n_resolved,
        "n_independent_batches": n_disjoint,
        "n_nonoverlapping_batches": n_disjoint,
        "n_batches": n_batches,
        "rule": (f"Review threshold: {MIN_RESOLVED_FOR_CALIBRATION} resolved forecasts and "
                 f"{MIN_INDEPENDENT_BATCHES} non-overlapping full batch windows. "
                 "Non-overlap does not establish independence or calibration."),
        "statement": (f"Not established: {n_resolved} resolved forecasts from {n_batches} batches; "
                      f"{n_disjoint} non-overlapping batch windows. "
                      + ("Review threshold met; dependence-aware validation still required." if eligible
                         else "Sample threshold not met; charts are descriptive only.")),
    }


def interval_score(lo: float, hi: float, y: float, alpha: float) -> float:
    """Gneiting–Raftery interval score on log prices (lower is better)."""
    lo, hi, y = math.log(lo), math.log(hi), math.log(y)
    score = hi - lo
    if y < lo:
        score += 2 / alpha * (lo - y)
    if y > hi:
        score += 2 / alpha * (y - hi)
    return score


def range_errors(quantiles: dict[str, float], realized: float) -> dict[str, Any]:
    q = {float(k): v for k, v in quantiles.items()}
    med = q.get(0.5)
    return {
        "realized": realized,
        "abs_log_error_median": abs(math.log(realized / med)) if med else None,
        "pct_error_median": (realized / med - 1) * 100 if med else None,
        "inside_50": q[0.25] <= realized <= q[0.75] if 0.25 in q and 0.75 in q else None,
        "inside_90": q[0.05] <= realized <= q[0.95] if 0.05 in q and 0.95 in q else None,
        "interval_score_90": interval_score(q[0.05], q[0.95], realized, 0.10) if 0.05 in q and 0.95 in q else None,
    }


def timing_error(predicted_median_days: float | None, actual_days: int | None) -> dict[str, Any]:
    if actual_days is None:
        return {"status": "censored", "error_days": None}
    if predicted_median_days is None:
        return {"status": "no prediction", "error_days": None}
    return {"status": "observed", "error_days": actual_days - predicted_median_days,
            "abs_error_days": abs(actual_days - predicted_median_days)}


def group_scores(records: Iterable[dict[str, Any]], key: str) -> dict[str, Any]:
    groups: dict[str, list[tuple[float, int]]] = defaultdict(list)
    for r in records:
        groups[str(r.get(key) or "unknown")].append((r["probability"], r["outcome"]))
    return {g: summarize_binary(pairs) for g, pairs in sorted(groups.items())}


def block_skill_interval(rows: Sequence[dict[str, Any]], block_size: int = 26,
                         draws: int = 1000) -> dict[str, Any]:
    """Paired moving-block bootstrap of Brier improvement, by weekly origin.

    All events at an origin stay together. 26 weekly origins cover roughly
    twice the longest 90-day horizon. This is descriptive, not proof of skill.
    """
    import random
    groups = defaultdict(list)
    for r in rows:
        groups[r["origin"]].append(
            brier(r["reference_probability"], r["outcome"]) - brier(r["p_ens"], r["outcome"]))
    origins = sorted(groups)
    n = len(origins)
    if n < 4 * block_size:
        return {"available": False, "origins": n, "reason": "Too few origins for block bootstrap"}
    blocks = [(sum(groups[o]), len(groups[o])) for o in origins]
    rng = random.Random(20261227)
    estimates = []
    for _ in range(draws):
        sample = []
        while len(sample) < n:
            start = rng.randrange(n - block_size + 1)
            sample.extend(blocks[start:start + block_size])
        sample = sample[:n]
        estimates.append(sum(x for x, _ in sample) / sum(k for _, k in sample))
    estimates.sort()
    return {"available": True, "origins": n, "block_origins": block_size, "draws": draws,
            "brier_improvement_ci95": [estimates[int(.025 * draws)], estimates[int(.975 * draws)]],
            "method": "Paired moving-block bootstrap; positive favors ensemble; assumes weekly origins"}


def backtest_summary(bt: dict[str, Any]) -> dict[str, Any]:
    if not bt.get("available"):
        return {"available": False, "reason": bt.get("reason")}
    rows = bt["rows"]
    out: dict[str, Any] = {"available": True, "first_origin": bt["first_origin"], "last_origin": bt["last_origin"],
                           "holdout_start": bt["holdout_start"], "fhs_history_start": bt["fhs_history_start"], "segments": {}}
    for segment in ("development", "holdout", "all"):
        seg_rows = [r for r in rows if segment == "all" or r["segment"] == segment]
        both = [r for r in seg_rows if r["p_fhs"] is not None]
        entry: dict[str, Any] = {"origins": len({r["origin"] for r in seg_rows}), "forecasts": len(seg_rows)}
        for model, field in (("FI-LN-1", "p_ln"), ("FI-FHS-1", "p_fhs"), ("ensemble", "p_ens")):
            pairs = [(r[field], r["outcome"]) for r in both]
            entry[model] = summarize_binary(pairs)
        by_h = {}
        for h in sorted({r["h"] for r in both}):
            hb = [r for r in both if r["h"] == h]
            by_h[str(h)] = {m: summarize_binary([(r[f], r["outcome"]) for r in hb])["brier"]
                            for m, f in (("FI-LN-1", "p_ln"), ("FI-FHS-1", "p_fhs"), ("ensemble", "p_ens"))}
        entry["brier_by_horizon"] = by_h
        matched = [r for r in both if r.get("reference_probability") is not None]
        entry["benchmark_comparison"] = {
            "reference": "Historical touch frequency using only windows completed by origin",
            "matched_n": len(matched),
            **{m: summarize_binary([(r[f], r["outcome"]) for r in matched],
                                    [r["reference_probability"] for r in matched])
               for m, f in (("FI-LN-1", "p_ln"), ("FI-FHS-1", "p_fhs"), ("ensemble", "p_ens"))},
        }
        entry["benchmark_uncertainty"] = block_skill_interval(matched)
        entry["benchmark_by_horizon"] = {
            str(h): summarize_binary([(r["p_ens"], r["outcome"]) for r in matched if r["h"] == h],
                                     [r["reference_probability"] for r in matched if r["h"] == h])
            for h in sorted({r["h"] for r in matched})
        }
        entry["calibration_ensemble"] = calibration_bins([(r["p_ens"], r["outcome"]) for r in both])
        rng = [r for r in bt["ranges"] if (segment == "all" or r["segment"] == segment) and r["ens"]]
        cov = {}
        for model in ("ln", "fhs", "ens"):
            in50 = [r[model][0.25] <= r["end"] <= r[model][0.75] for r in rng if r[model]]
            in90 = [r[model][0.05] <= r["end"] <= r[model][0.95] for r in rng if r[model]]
            cov[model] = {"n": len(in90), "inside_50": sum(in50) / len(in50) if in50 else None,
                          "inside_90": sum(in90) / len(in90) if in90 else None}
        entry["interval_coverage"] = cov
        out["segments"][segment] = entry
    hold = out["segments"]["holdout"]
    ln_b, fhs_b = hold["FI-LN-1"]["brier"], hold["FI-FHS-1"]["brier"]
    if ln_b is not None and fhs_b is not None:
        better = "FI-FHS-1" if fhs_b < ln_b else "FI-LN-1"
        cov = hold["interval_coverage"]
        diagnosis = []
        for name, key in (("FI-LN-1", "ln"), ("FI-FHS-1", "fhs"), ("ensemble", "ens")):
            c90 = (cov.get(key) or {}).get("inside_90")
            if c90 is None:
                continue
            verdict = "too narrow" if c90 < 0.85 else "too wide" if c90 > 0.95 else "close to nominal"
            diagnosis.append(f"{name} 90% ranges held {c90:.0%} of holdout outcomes: {verdict}.")
        out["model_review"] = {
            "holdout_better_model": better,
            "holdout_brier_gap": abs(ln_b - fhs_b),
            "interval_diagnosis": diagnosis,
            "action": ("Recorded as a candidate for the next model version. The published ensemble is not re-weighted "
                       "automatically: weights change only with a version bump and a fresh holdout."),
        }
    out["caveats"] = [
        "Weekly origins with 30- and 90-day windows overlap, so neighbouring forecasts are strongly correlated; the effective sample is far smaller than the row count.",
        "Bitcoin is a survivor. A backtest on the asset that survived overstates how reliable the same model would be across crypto assets in general.",
        "The backtest scores simulated forecasts made with the published model rules. It is not the record of published forecasts; that record starts with the live ledger.",
        "Outcomes use Coin Metrics daily reference-rate closes. Intraday wicks are not counted.",
    ]
    return out
