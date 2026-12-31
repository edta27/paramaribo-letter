"""Diagnose the published 48-week audit misses on public Coinbase OHLC.

This reconstruction is diagnostic. It is not a held-out score and it is not used
to choose parameters.
"""

from __future__ import annotations

import math
from datetime import date, timedelta
from typing import Any

from .data import load_ohlc, FIXTURE_ROOT
from .models import realized_vol
from .stats import gbm_min_quantile, gbm_touch_prob, sample_stdev, zero_price_growth_drift

# Published audit calendar: Monday close, Tuesday gap, Wednesday-Tuesday lows.
AUDIT_WEEKS = [
    date(2026, 1, 7), date(2026, 1, 14), date(2026, 1, 21), date(2026, 1, 28),
    date(2026, 2, 4), date(2026, 2, 11), date(2026, 2, 18), date(2026, 2, 25),
    date(2026, 3, 4), date(2026, 3, 11), date(2026, 3, 18), date(2026, 3, 25),
    date(2026, 4, 1), date(2026, 4, 8), date(2026, 4, 15), date(2026, 4, 22),
    date(2026, 4, 29), date(2026, 5, 6), date(2026, 5, 13), date(2026, 5, 20),
    date(2026, 5, 27), date(2026, 6, 3), date(2026, 6, 10), date(2026, 6, 17),
    date(2026, 6, 24), date(2026, 7, 1), date(2026, 7, 8), date(2026, 7, 15),
    date(2026, 7, 22), date(2026, 7, 29), date(2026, 8, 5), date(2026, 8, 12),
    date(2026, 8, 19), date(2026, 8, 26), date(2026, 9, 2), date(2026, 9, 9),
    date(2026, 9, 16), date(2026, 9, 23), date(2026, 9, 30), date(2026, 10, 7),
    date(2026, 10, 14), date(2026, 10, 21), date(2026, 10, 28), date(2026, 11, 4),
    date(2026, 11, 11), date(2026, 11, 18), date(2026, 11, 25), date(2026, 12, 2),
]


def _by_date(rows):
    return {r["date"]: i for i, r in enumerate(rows)}


def reconstruct_audit_asset(rows: list[dict[str, Any]], asset: str) -> dict[str, Any]:
    idx = _by_date(rows)
    closes = [r["close"] for r in rows]
    weeks = []
    for week_start in AUDIT_WEEKS:
        monday = week_start - timedelta(days=2)  # Wednesday start -> Monday origin
        tuesday_end = week_start + timedelta(days=6)
        if monday not in idx or tuesday_end not in idx:
            weeks.append({"week_start": week_start.isoformat(), "available": False, "reason": "missing Coinbase day"})
            continue
        t = idx[monday]
        if t < 90:
            weeks.append({"week_start": week_start.isoformat(), "available": False, "reason": "warmup"})
            continue
        window = [rows[idx[week_start + timedelta(days=k)]] for k in range(7) if (week_start + timedelta(days=k)) in idx]
        if len(window) < 7:
            weeks.append({"week_start": week_start.isoformat(), "available": False, "reason": "incomplete window"})
            continue
        if rows[t].get("bad_tick") or any(r.get("bad_tick") for r in window):
            weeks.append({"week_start": week_start.isoformat(), "available": False, "reason": "bad tick in window"})
            continue
        spot = rows[t]["close"]
        sigma = realized_vol(closes, t, 90)
        # Audit: integrate the one-day gap and the seven-day window => 8-day continuous min.
        # Published rule: geometric Brownian motion with zero expected price growth.
        horizon = 8
        mu = zero_price_growth_drift(sigma)
        median_low = gbm_min_quantile(spot, sigma, horizon, 0.50, mu=mu)
        q20 = gbm_min_quantile(spot, sigma, horizon, 0.20, mu=mu)
        actual = min(r["low"] for r in window)
        drop = actual / spot - 1.0
        # Realized vol in the forecast window vs the 90-day estimate.
        win_closes = [spot] + [r["close"] for r in rows[t + 1: idx[tuesday_end] + 1]]
        win_rets = [math.log(win_closes[i] / win_closes[i - 1]) for i in range(1, len(win_closes))]
        win_vol = sample_stdev(win_rets)
        weeks.append({
            "available": True,
            "week_start": week_start.isoformat(),
            "origin": monday.isoformat(),
            "spot": spot,
            "sigma90": sigma,
            "model_median": median_low,
            "model_q20": q20,
            "actual_low": actual,
            "drop_pct": drop * 100.0,
            "signed_pct_error": (median_low / actual - 1.0) * 100.0,
            "q20_breached": actual < q20,
            "p_drop_20": gbm_touch_prob(spot, spot * 0.8, sigma, horizon, mu=mu),
            "window_vol": win_vol,
            "vol_ratio_window_to_90d": None if not win_vol or not sigma else win_vol / sigma,
            "tail20": drop <= -0.20,
        })
    scored = [w for w in weeks if w.get("available")]
    tail = [w for w in scored if w["tail20"]]
    return {
        "asset": asset,
        "n_weeks": len(scored),
        "n_tail20": len(tail),
        "tail_all_median_too_high": all(w["model_median"] > w["actual_low"] for w in tail) if tail else None,
        "tail_mean_signed_pct_error": (sum(w["signed_pct_error"] for w in tail) / len(tail)) if tail else None,
        "tail_max_signed_pct_error": max((w["signed_pct_error"] for w in tail), default=None),
        "tail_q20_breach_count": sum(1 for w in tail if w["q20_breached"]),
        "tail_mean_vol_ratio": (sum(w["vol_ratio_window_to_90d"] for w in tail if w["vol_ratio_window_to_90d"]) / max(1, sum(1 for w in tail if w["vol_ratio_window_to_90d"]))),
        "nontail_mean_abs_pct_error": (
            sum(abs(w["signed_pct_error"]) for w in scored if not w["tail20"]) / max(1, sum(1 for w in scored if not w["tail20"]))
        ),
        "weeks": weeks,
        "tail_weeks": tail,
    }


def run_diagnosis() -> dict[str, Any]:
    pengu = load_ohlc(FIXTURE_ROOT / "pengu-usd-coinbase.csv")
    btc = load_ohlc(FIXTURE_ROOT / "btc-usd-coinbase.csv")
    return {
        "note": (
            "Reconstruction uses Coinbase OHLC, not the Equibles feed named on the published audit. "
            "Price levels will not match the published table exactly. The question is whether the same "
            "rule still misses large PENGU drawdowns."
        ),
        "PENGU": reconstruct_audit_asset(pengu, "PENGU"),
        "BTC": reconstruct_audit_asset(btc, "BTC"),
        "hypotheses": hypothesis_checks(pengu, btc),
    }


def hypothesis_checks(pengu, btc) -> dict[str, Any]:
    pengu_diag = reconstruct_audit_asset(pengu, "PENGU")
    btc_diag = reconstruct_audit_asset(btc, "BTC")
    tail = pengu_diag["tail_weeks"]
    return {
        "median_point_forecast_is_not_a_tail_forecast": {
            "supported": bool(tail) and all(w["model_median"] > w["actual_low"] for w in tail),
            "detail": "The published point forecast is the median of the weekly-low distribution. In a >20% drop week the realized low is in the left tail, so the median is expected to sit above the realized low.",
            "pengu_tail_q20_breaches": pengu_diag["tail_q20_breach_count"],
            "pengu_tail_n": pengu_diag["n_tail20"],
        },
        "normal_gbm_understates_fat_tails": {
            "supported": bool(tail) and pengu_diag["tail_q20_breach_count"] == pengu_diag["n_tail20"],
            "detail": "If only the median were the problem, the 20th percentile of the same normal model would still cover most crash weeks. On Coinbase OHLC the reconstructed 20th percentile was breached in every PENGU >20% week.",
            "pengu_tail_q20_breaches": pengu_diag["tail_q20_breach_count"],
            "btc_tail_q20_breaches": btc_diag["tail_q20_breach_count"],
            "btc_tail_n": btc_diag["n_tail20"],
        },
        "volatility_window_lags_regime_shift": {
            "supported": bool(tail) and (pengu_diag["tail_mean_vol_ratio"] or 0) > 1.2,
            "pengu_tail_mean_window_vol_over_90d": pengu_diag["tail_mean_vol_ratio"],
            "btc_tail_mean_window_vol_over_90d": btc_diag["tail_mean_vol_ratio"],
        },
        "clipping_or_floors": {
            "supported": False,
            "detail": "The published audit formula and the live FI-LN-1 / FI-FHS-1 code have no weekly-low floor or clip. Live touch probabilities are monotonically capped after estimation; that adjustment is not part of the 48-week audit.",
        },
        "lookahead_in_rule_selection": {
            "supported": True,
            "detail": "The audit page states that the price source and comparison rules were chosen after seeing market history. Each weekly estimate still used only earlier prices.",
        },
        "pengu_limited_history": {
            "supported": True,
            "detail": "Coinbase PENGU-USD starts 2025-02-13. Live FI PENGU FHS history starts 2026-01-10. A 90-day window on a young meme coin has few independent crash observations.",
        },
        "intraday_low_vs_close_mismatch": {
            "supported": True,
            "detail": "The 48-week audit scores daily lows. Live Controller events are defined on daily UTC closes. Intraday lows are deeper than closes, so a close-calibrated range understates traded lows.",
        },
    }
