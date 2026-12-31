"""Partial point-in-time reconstruction of Emily's published scoring rules.

Unavailable live inputs stay missing. The reconstruction never writes history
and never edits published scores. Thresholds are imported from update_emily.
"""

from __future__ import annotations

import importlib.util
import statistics
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from .data import asof_value, fred_snapshot, pct_change
from .protocol import CONSUMER_LAG_DAYS, FRED_LAG_DAYS, MIN_USABLE_WEIGHT

ROOT = Path(__file__).resolve().parents[2]


def load_emily_module():
    spec = importlib.util.spec_from_file_location("update_emily", ROOT / "scripts" / "update_emily.py")
    if spec is None or spec.loader is None:
        raise RuntimeError("could not load scripts/update_emily.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


EMILY = load_emily_module()


def _btc_changes(by_date: dict[date, dict[str, Any]], origin: date) -> dict[str, float] | None:
    today = by_date.get(origin)
    prev = by_date.get(origin - timedelta(days=1))
    week = by_date.get(origin - timedelta(days=7))
    if not today or not prev or not week:
        return None
    c24 = pct_change(today["close"], prev["close"])
    c7 = pct_change(today["close"], week["close"])
    if c24 is None or c7 is None:
        return None
    return {"price": today["close"], "change_24h": c24, "change_7d": c7}


def _macro_asof(fred: dict[str, list[tuple[date, float]]], origin: date) -> dict[str, dict[str, Any]]:
    asof = origin - timedelta(days=FRED_LAG_DAYS)
    mapping = {
        "vix": "VIXCLS",
        "ten_year": "DGS10",
        "hy": "BAMLH0A0HYM2",
        "oil": "DCOILWTICO",
        "dollar": "DTWEXBGS",
        "sp500": "SP500",
        "nasdaq": "NASDAQCOM",
    }
    out = {}
    for key, series_id in mapping.items():
        snap = fred_snapshot(fred[series_id], asof)
        if snap:
            out[key] = snap
    return out


def _consumer_asof(fred: dict[str, list[tuple[date, float]]], origin: date) -> dict[str, Any] | None:
    asof = origin - timedelta(days=CONSUMER_LAG_DAYS)
    series = {}
    for key, series_id in (
        ("real_spending", "PCEC96"),
        ("real_income", "DSPIC96"),
        ("saving_rate", "PSAVERT"),
        ("sentiment", "UMCSENT"),
    ):
        snap = fred_snapshot(fred[series_id], asof, lookback_days=400)
        if snap:
            series[key] = snap
    if not {"real_spending", "real_income", "saving_rate", "sentiment"}.issubset(series):
        return None
    spending_change = series["real_spending"].get("change_3obs_pct")
    income_change = series["real_income"].get("change_3obs_pct")
    if not isinstance(spending_change, (int, float)) or not isinstance(income_change, (int, float)):
        return None
    gap = spending_change - income_change
    saving_rate = series["saving_rate"]["value"]
    sentiment_index = series["sentiment"]["value"]
    raw = statistics.mean([
        92 if gap >= 1.5 else 75 if gap >= 0.75 else 55 if gap >= 0.25 else 30 if gap >= 0 else 18,
        92 if saving_rate < 3 else 76 if saving_rate < 4 else 58 if saving_rate < 5 else 38 if saving_rate < 6 else 20,
        88 if sentiment_index < 60 else 72 if sentiment_index < 70 else 56 if sentiment_index < 80 else 40 if sentiment_index < 90 else 22,
    ])
    return {
        "score": round(raw),
        "spending_income_gap_3obs_pp": gap,
        "saving_rate_pct": saving_rate,
        "sentiment_index": sentiment_index,
        "date": min(row["date"] for row in series.values()),
    }


def reconstruct_origin(
    origin: date,
    by_date: dict[date, dict[str, Any]],
    fred: dict[str, list[tuple[date, float]]],
    fear_greed: list[tuple[date, float]],
    stables: list[tuple[date, float]],
) -> dict[str, Any]:
    missing: list[str] = [
        "CoinPaprika breadth, dominance, market cap, and volume-to-cap",
        "OKX and CoinMarketCap leverage, funding, open interest, and liquidations",
        "ETF flows (explicitly unscored in the live model)",
        "CPI (not an input to the live vulnerability formula)",
    ]
    btc = _btc_changes(by_date, origin)
    macro = _macro_asof(fred, origin)
    consumer = _consumer_asof(fred, origin)
    equity_rates = EMILY.equity_rates_divergence(macro) if macro else None

    sentiment = None
    fgi = asof_value(fear_greed, origin)
    if fgi and btc:
        value = fgi[1]
        fgi_risk = 0.9 if value >= 80 else 0.7 if value >= 70 else 0.5 if value >= 60 else 0.35 if value >= 40 else 0.55 if value >= 20 else 0.75
        move = abs(btc["change_7d"])
        move_risk = 0.9 if move >= 15 else 0.68 if move >= 8 else 0.45 if move >= 4 else 0.22
        sentiment = fgi_risk * 0.6 + move_risk * 0.4
    elif not fgi:
        missing.append("Fear and Greed")

    macro_bits: list[float] = []
    if "vix" in macro:
        v = macro["vix"]["value"]
        macro_bits.append(1.0 if v >= 40 else 0.82 if v >= 30 else 0.62 if v >= 25 else 0.42 if v >= 20 else 0.22 if v >= 15 else 0.12)
    if "hy" in macro:
        v = macro["hy"]["value"]
        macro_bits.append(1.0 if v >= 6 else 0.78 if v >= 5 else 0.58 if v >= 4 else 0.35 if v >= 3 else 0.18)
    if "ten_year" in macro:
        v = macro["ten_year"]["value"]
        macro_bits.append(0.9 if v >= 5.25 else 0.72 if v >= 5 else 0.55 if v >= 4.5 else 0.38 if v >= 4 else 0.2)
    if "oil" in macro:
        v = macro["oil"]["value"]
        change = abs(macro["oil"].get("change_5obs_pct") or 0)
        level = 0.78 if v >= 110 else 0.62 if v >= 95 else 0.48 if v >= 80 else 0.3 if v >= 65 else 0.18
        shock = 0.8 if change >= 12 else 0.6 if change >= 8 else 0.4 if change >= 4 else 0.2
        macro_bits.append(level * 0.65 + shock * 0.35)
    if "dollar" in macro:
        change = macro["dollar"].get("change_5obs_pct") or 0
        macro_bits.append(0.75 if change >= 2 else 0.55 if change >= 1 else 0.35 if change >= 0 else 0.2)
    macro_risk = statistics.mean(macro_bits) if macro_bits else None

    liquidity_bits: list[float] = []
    stable_now = asof_value(stables, origin)
    stable_prev = asof_value(stables, origin - timedelta(days=7))
    stable_change = None
    if stable_now and stable_prev and stable_prev[1] > 0:
        stable_change = pct_change(stable_now[1], stable_prev[1])
        if stable_change is not None:
            liquidity_bits.append(0.9 if stable_change <= -2 else 0.7 if stable_change <= -1 else 0.48 if stable_change < 0 else 0.2 if stable_change < 1 else 0.12)
    else:
        missing.append("DefiLlama stablecoin 7-day change")
    liquidity_risk = statistics.mean(liquidity_bits) if liquidity_bits else None

    consumer_risk = None if consumer is None else consumer["score"] / 100.0

    vulnerability = None
    vulnerability_detail: list[dict[str, Any]] = []
    usable_weight = 0.0
    try:
        vulnerability, vulnerability_detail = EMILY.weighted_score([
            ("Leverage and crowding", None, 23),
            ("Momentum and sentiment", sentiment, 14),
            ("Crypto concentration", None, 13),
            ("Cross-market transmission", macro_risk, 22),
            ("Liquidity and absorption", liquidity_risk, 10),
            ("Consumer exhaustion", consumer_risk, 10),
            ("Equity-rates divergence", equity_rates["score"] / 100 if equity_rates else None, 8),
        ])
        usable_weight = sum(item["weight"] for item in vulnerability_detail)
    except RuntimeError:
        vulnerability = None

    price_damage = None
    if btc:
        price_damage = 0.05
        c24 = btc["change_24h"]
        c7 = btc["change_7d"]
        if c24 <= -12 or c7 <= -20:
            price_damage = 1.0
        elif c24 <= -8 or c7 <= -15:
            price_damage = 0.82
        elif c24 <= -5 or c7 <= -10:
            price_damage = 0.62
        elif c24 <= -2.5 or c7 <= -6:
            price_damage = 0.38
        elif c24 < 0:
            price_damage = 0.18

    vol_stress = None
    if "vix" in macro:
        v = macro["vix"]["value"]
        vol_stress = 1.0 if v >= 40 else 0.78 if v >= 30 else 0.55 if v >= 25 else 0.32 if v >= 20 else 0.12
    credit_stress = None
    if "hy" in macro:
        level = macro["hy"]["value"]
        delta = macro["hy"].get("change_5obs") or 0
        credit_stress = 1.0 if level >= 6 or delta >= 1 else 0.72 if level >= 5 or delta >= 0.6 else 0.45 if level >= 4 or delta >= 0.3 else 0.12
    cross_asset = None
    if "sp500" in macro:
        change = macro["sp500"].get("change_5obs_pct") or 0
        cross_asset = 1.0 if change <= -8 else 0.75 if change <= -5 else 0.5 if change <= -3 else 0.28 if change <= -1 else 0.08
    stable_stress = None
    if stable_change is not None:
        stable_stress = 0.9 if stable_change <= -3 else 0.65 if stable_change <= -2 else 0.4 if stable_change <= -1 else 0.08

    active = None
    active_detail: list[dict[str, Any]] = []
    try:
        active, active_detail = EMILY.weighted_score([
            ("BTC price damage", price_damage, 30),
            ("Equity volatility", vol_stress, 20),
            ("Credit synchronization", credit_stress, 20),
            ("Cross-asset selling", cross_asset, 15),
            ("Forced deleveraging", None, 10),
            ("Stablecoin contraction", stable_stress, 5),
        ])
    except RuntimeError:
        active = None

    return {
        "date": origin.isoformat(),
        "partial_vulnerability": vulnerability,
        "partial_active": active,
        "equity_rates_divergence": equity_rates["score"] if equity_rates else None,
        "usable_vulnerability_weight": usable_weight,
        "min_usable_weight": MIN_USABLE_WEIGHT,
        "vulnerability_components": vulnerability_detail,
        "active_components": active_detail,
        "missing": missing,
        "btc_change_7d_pct": None if not btc else btc["change_7d"],
        "hy": None if "hy" not in macro else macro["hy"]["value"],
        "vix": None if "vix" not in macro else macro["vix"]["value"],
    }
