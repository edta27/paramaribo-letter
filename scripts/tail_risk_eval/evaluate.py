"""Chronological walk-forward evaluation. Uses only data available at each origin."""

from __future__ import annotations

import math
from datetime import date, timedelta
from typing import Any, Sequence

from forecast_intelligence.forecast import PriceModels

from .data import closes, load_primary_series
from .models import ewma_vol_path, forecast_origin
from .protocol import (
    BTC_DEV_END,
    BTC_DEV_START,
    BTC_TEST_END,
    BTC_TEST_START,
    BOOTSTRAP_BLOCK_WEEKS,
    BOOTSTRAP_DRAWS,
    BOOTSTRAP_SEED,
    CONTROLLER_HORIZONS,
    ORIGIN_WEEKDAY,
    PENGU_DEV_END,
    PENGU_DEV_START,
    PENGU_TEST_END,
    PENGU_TEST_START,
    PINBALL_QUANTILES,
    PROTOCOL_FROZEN_ON,
    PROTOCOL_ID,
    TAIL_DROP_THRESHOLDS,
    WEEKLY_HORIZON_DAYS,
    WEEKLY_LOW_QUANTILES,
    WILSON_Z,
)
from .stats import brier, block_bootstrap_mean, mean, pinball, wilson_interval

ASSET_SPLITS = {
    "BTC": {
        "dev_start": BTC_DEV_START,
        "dev_end": BTC_DEV_END,
        "test_start": BTC_TEST_START,
        "test_end": BTC_TEST_END,
    },
    "PENGU": {
        "dev_start": PENGU_DEV_START,
        "dev_end": PENGU_DEV_END,
        "test_start": PENGU_TEST_START,
        "test_end": PENGU_TEST_END,
    },
}

SCORED_METHODS = (
    "audit_gbm90",
    "audit_prior_7d_low",
    "audit_median_12w_decline",
    "fi_ln_blend",
    "fi_fhs",
    "fi_ensemble",
    "hs_90",
    "hs_180",
    "hs_365",
    "ewma_normal",
    "student_t_df5",
    "naive_worst_4w",
    "naive_worst_12w",
)


def segment_for(asset: str, origin: date, window_end: date) -> str | None:
    split = ASSET_SPLITS[asset]
    if split["dev_start"] <= origin <= split["dev_end"] and window_end <= split["dev_end"]:
        return "development"
    if split["test_start"] <= origin <= split["test_end"] and window_end <= split["test_end"]:
        return "test"
    return None


def weekly_outcome(rows: Sequence[dict[str, Any]], t: int, use_lows: bool) -> dict[str, Any] | None:
    horizon = WEEKLY_HORIZON_DAYS
    if t + horizon >= len(rows):
        return None
    window = rows[t + 1:t + horizon + 1]
    if len(window) < horizon:
        return None
    if rows[t].get("bad_tick") or any(r.get("bad_tick") for r in window):
        return None
    # Require consecutive calendar days.
    for i, row in enumerate(window, start=1):
        if row["date"] != rows[t]["date"] + timedelta(days=i):
            return None
    spot = rows[t]["close"]
    trough = min((r["low"] if use_lows else r["close"]) for r in window)
    return {
        "window_end": window[-1]["date"],
        "weekly_low": trough,
        "drop": trough / spot - 1.0,
        "end_close": window[-1]["close"],
    }


def iter_origins(rows: Sequence[dict[str, Any]]) -> list[int]:
    return [i for i, row in enumerate(rows) if row["date"].weekday() == ORIGIN_WEEKDAY]


def score_rows(records: list[dict[str, Any]], method: str) -> dict[str, Any]:
    usable = [r for r in records if r["methods"].get(method) and (
        r["methods"][method].get("quantiles") or r["methods"][method].get("point") is not None
    )]
    n = len(usable)
    out: dict[str, Any] = {"n": n, "n_nonoverlap": _nonoverlap_count(usable)}
    if n == 0:
        return out

    point_errors = []
    signed_errors = []
    tail_weeks = []
    for r in usable:
        point = r["methods"][method].get("point")
        if point is None:
            q = r["methods"][method].get("quantiles") or {}
            point = q.get(0.50)
        if point is None or r["weekly_low"] <= 0:
            continue
        err = (point / r["weekly_low"] - 1.0) * 100.0
        signed_errors.append(err)
        point_errors.append(abs(err))
        if r["drop"] <= -0.20:
            tail_weeks.append({
                "origin": r["origin"],
                "drop_pct": r["drop"] * 100.0,
                "point": point,
                "actual": r["weekly_low"],
                "signed_pct_error": err,
                "too_high": point > r["weekly_low"],
            })
    out["point_mae_pct"] = mean(point_errors)
    out["point_mae_ci95"] = block_bootstrap_mean(point_errors, BOOTSTRAP_BLOCK_WEEKS, BOOTSTRAP_DRAWS, BOOTSTRAP_SEED)["ci95"] if point_errors else None
    out["tail20"] = {
        "n": len(tail_weeks),
        "all_point_too_high": all(w["too_high"] for w in tail_weeks) if tail_weeks else None,
        "mean_signed_pct_error": mean([w["signed_pct_error"] for w in tail_weeks]),
        "max_signed_pct_error": max((w["signed_pct_error"] for w in tail_weeks), default=None),
        "weeks": tail_weeks,
    }

    coverage = {}
    pinball_scores = {}
    q_rows = [r for r in usable if r["methods"][method].get("quantiles")]
    for q in WEEKLY_LOW_QUANTILES:
        hits = []
        losses = []
        for r in q_rows:
            qhat = r["methods"][method]["quantiles"].get(q)
            if qhat is None:
                continue
            covered = 1.0 if r["weekly_low"] >= qhat else 0.0
            hits.append(covered)
            if q in PINBALL_QUANTILES:
                losses.append(pinball(math.log(r["weekly_low"]), math.log(qhat), q))
        k = int(sum(hits))
        nn = len(hits)
        coverage[str(q)] = {
            "n": nn,
            "empirical": (sum(hits) / nn) if nn else None,
            "nominal": 1.0 - q,
            "wilson95": list(wilson_interval(k, nn, WILSON_Z)) if nn else None,
            "block_ci95": block_bootstrap_mean(hits, BOOTSTRAP_BLOCK_WEEKS, BOOTSTRAP_DRAWS, BOOTSTRAP_SEED + int(q * 100))["ci95"] if hits else None,
        }
        if q in PINBALL_QUANTILES:
            pinball_scores[str(q)] = {
                "n": len(losses),
                "mean": mean(losses),
                "ci95": block_bootstrap_mean(losses, BOOTSTRAP_BLOCK_WEEKS, BOOTSTRAP_DRAWS, BOOTSTRAP_SEED + 7)["ci95"] if losses else None,
            }
    out["coverage"] = coverage
    out["pinball_log"] = pinball_scores

    exceed = {}
    p_rows = [r for r in usable if r["methods"][method].get("p_drop_20") is not None]
    for thresh in TAIL_DROP_THRESHOLDS:
        realized = [1 if r["drop"] <= -thresh else 0 for r in usable]
        exceed[str(thresh)] = {
            "n": len(realized),
            "rate": mean(realized),
            "wilson95": list(wilson_interval(sum(realized), len(realized), WILSON_Z)) if realized else None,
        }
    out["exceedance"] = exceed

    if p_rows:
        pairs = [(r["methods"][method]["p_drop_20"], 1 if r["drop"] <= -0.20 else 0) for r in p_rows]
        out["drawdown_prob_20"] = {
            "n": len(pairs),
            "mean_p": mean([p for p, _ in pairs]),
            "base_rate": mean([o for _, o in pairs]),
            "brier": mean([brier(p, o) for p, o in pairs]),
            "brier_ci95": block_bootstrap_mean([brier(p, o) for p, o in pairs], BOOTSTRAP_BLOCK_WEEKS, BOOTSTRAP_DRAWS, BOOTSTRAP_SEED + 20)["ci95"],
        }
    else:
        out["drawdown_prob_20"] = {"n": 0}
    return out


def _nonoverlap_count(records: list[dict[str, Any]]) -> int:
    count = 0
    last_end = None
    for r in sorted(records, key=lambda x: x["origin"]):
        start = date.fromisoformat(r["origin"])
        end = date.fromisoformat(r["window_end"])
        if last_end is None or start > last_end:
            count += 1
            last_end = end
    return count


def evaluate_asset(asset: str, rows: list[dict[str, Any]], use_lows: bool) -> dict[str, Any]:
    pm = PriceModels(closes(rows))
    sig = ewma_vol_path([r["close"] for r in rows])
    records = []
    for t in iter_origins(rows):
        outcome = weekly_outcome(rows, t, use_lows=use_lows)
        if outcome is None:
            continue
        origin = rows[t]["date"]
        segment = segment_for(asset, origin, outcome["window_end"])
        if segment is None:
            continue
        fc = forecast_origin(rows, t, asset, pm, sig, use_lows=use_lows)
        records.append({
            "asset": asset,
            "origin": origin.isoformat(),
            "window_end": outcome["window_end"].isoformat(),
            "segment": segment,
            "spot": fc["spot"],
            "weekly_low": outcome["weekly_low"],
            "drop": outcome["drop"],
            "sigma90": fc["sigma90"],
            "sigma_blend": fc["sigma_blend"],
            "methods": fc["methods"],
        })
    summary = {"asset": asset, "use_lows": use_lows, "segments": {}}
    for segment in ("development", "test"):
        seg_rows = [r for r in records if r["segment"] == segment]
        summary["segments"][segment] = {
            "n_origins": len(seg_rows),
            "first_origin": seg_rows[0]["origin"] if seg_rows else None,
            "last_origin": seg_rows[-1]["origin"] if seg_rows else None,
            "methods": {m: score_rows(seg_rows, m) for m in SCORED_METHODS},
        }
    summary["n_records"] = len(records)
    return summary


def controller_horizon_coverage(asset: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Score live FI 30/90-day close-range coverage with the published holdout split."""
    series = closes(rows)
    if asset == "BTC" and len(series) < 400:
        return {"available": False, "reason": "short BTC history"}
    if len(series) < 150:
        return {"available": False, "reason": "short history"}
    pm = PriceModels(series)
    split = ASSET_SPLITS[asset]
    out = {"available": True, "horizons": {}}
    for h in CONTROLLER_HORIZONS:
        recs = []
        for t in iter_origins(rows):
            if t + h >= pm.n:
                continue
            origin = pm.dates[t]
            end = pm.dates[t + h]
            segment = None
            if split["dev_start"] <= origin <= split["dev_end"] and end <= split["dev_end"]:
                segment = "development"
            elif split["test_start"] <= origin <= split["test_end"] and end <= split["test_end"]:
                segment = "test"
            if segment is None:
                continue
            sigma = pm.blended_sigma(t)
            if sigma is None:
                continue
            spot = pm.prices[t]
            future = pm.prices[t + 1:t + h + 1]
            fmin = min(future)
            end_close = pm.prices[t + h]
            ln_q05 = pm.ln_quantile(spot, sigma, h, 0.05)
            idx = pm.eligible(t, h)
            fhs_q = pm.fhs_quantiles(t, h, (0.05, 0.50), idx) if idx else None
            recs.append({
                "segment": segment,
                "origin": origin.isoformat(),
                "fmin": fmin,
                "end_close": end_close,
                "ln_q05": ln_q05,
                "fhs_q05": None if not fhs_q else fhs_q[0.05],
                "touch_20": 1 if fmin <= spot * 0.8 else 0,
                "p_ln_20": pm.ln_touch(spot, spot * 0.8, sigma, h),
                "p_fhs_20": pm.fhs_touch(t, h, spot * 0.8, idx)[0] if idx else None,
            })
        horizon_out = {}
        for segment in ("development", "test"):
            seg = [r for r in recs if r["segment"] == segment]
            # Live FI quantiles are terminal-close quantiles. Coverage uses the horizon-end close.
            # Path minima are scored separately through the 20% touch probabilities.
            ln_hits = [1.0 if r["end_close"] >= r["ln_q05"] else 0.0 for r in seg]
            fhs_hits = [1.0 if r["fhs_q05"] is not None and r["end_close"] >= r["fhs_q05"] else 0.0 for r in seg if r["fhs_q05"] is not None]
            ln_pairs = [(r["p_ln_20"], r["touch_20"]) for r in seg]
            fhs_pairs = [(r["p_fhs_20"], r["touch_20"]) for r in seg if r["p_fhs_20"] is not None]
            horizon_out[segment] = {
                "n": len(seg),
                "ln_q05_coverage": mean(ln_hits),
                "ln_q05_wilson95": list(wilson_interval(int(sum(ln_hits)), len(ln_hits))) if ln_hits else None,
                "fhs_q05_coverage": mean(fhs_hits),
                "touch20_rate": mean([r["touch_20"] for r in seg]),
                "ln_touch20_brier": mean([brier(p, o) for p, o in ln_pairs]) if ln_pairs else None,
                "ln_touch20_mean_p": mean([p for p, _ in ln_pairs]) if ln_pairs else None,
                "fhs_touch20_brier": mean([brier(p, o) for p, o in fhs_pairs]) if fhs_pairs else None,
                "fhs_touch20_mean_p": mean([p for p, _ in fhs_pairs]) if fhs_pairs else None,
            }
        out["horizons"][str(h)] = horizon_out
    return out


def run_evaluation() -> dict[str, Any]:
    series = load_primary_series()
    result = {
        "protocol_id": PROTOCOL_ID,
        "protocol_frozen_on": PROTOCOL_FROZEN_ON.isoformat(),
        "split": ASSET_SPLITS,
        "weekly_low_intraday": {},
        "weekly_low_close": {},
        "controller_horizons": {},
    }
    for asset, rows in series.items():
        result["weekly_low_intraday"][asset] = evaluate_asset(asset, rows, use_lows=True)
        result["weekly_low_close"][asset] = evaluate_asset(asset, rows, use_lows=False)
        result["controller_horizons"][asset] = controller_horizon_coverage(asset, rows)
    return result
