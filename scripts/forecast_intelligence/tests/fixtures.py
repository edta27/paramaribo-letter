"""Synthetic, clearly labelled test data. Never written to public/ or research/."""

from __future__ import annotations

import csv
import json
import math
import random
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from forecast_intelligence import sources


def random_walk(start: date, days: int, p0: float, vol: float, seed: int, drift: float = 0.0,
                shocks: dict[int, float] | None = None) -> list[tuple[date, float]]:
    rng = random.Random(seed)
    out, p = [], p0
    for i in range(days):
        if i:
            p *= math.exp(drift + vol * rng.gauss(0, 1) + (shocks or {}).get(i, 0.0))
        out.append((start + timedelta(days=i), p))
    return out


def cycle_series() -> list[tuple[date, float]]:
    """Deterministic boom-bust path with three completed >50% drawdowns and one open bear."""
    pts = [(date(2010, 7, 18), 0.1), (date(2011, 6, 8), 30.0), (date(2011, 11, 18), 2.0), (date(2013, 11, 30), 1150.0),
           (date(2015, 1, 14), 170.0), (date(2017, 12, 16), 19500.0), (date(2018, 12, 15), 3200.0),
           (date(2021, 11, 8), 67500.0), (date(2022, 11, 21), 15700.0), (date(2025, 10, 6), 125000.0),
           (date(2026, 6, 30), 58000.0), (date(2026, 8, 20), 82000.0), (date(2026, 12, 10), 47000.0)]
    rng = random.Random(7)
    out = []
    for (d0, p0), (d1, p1) in zip(pts, pts[1:]):
        n = (d1 - d0).days
        for k in range(n):
            frac = k / n
            base = math.exp(math.log(p0) + (math.log(p1) - math.log(p0)) * frac)
            wiggle = 1 + 0.02 * math.sin(k / 9.0) + 0.01 * rng.uniform(-1, 1) if 0 < k else 1
            out.append((d0 + timedelta(days=k), base * wiggle))
    out.append(pts[-1])
    return out


def write_data_dir(root: Path, btc: list[tuple[date, float]], pengu: list[tuple[date, float]] | None, now: datetime,
                   fred_overrides: dict[str, list[tuple[date, float]]] | None = None) -> Path:
    data = root / "data"
    (data / "fred").mkdir(parents=True, exist_ok=True)
    (data / "coingecko").mkdir(parents=True, exist_ok=True)
    with (data / "btc-coinmetrics.csv").open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["date", "price_usd", "mvrv"])
        for i, (d, p) in enumerate(btc):
            w.writerow([d.isoformat(), p, 0.9 + 0.5 * math.sin(i / 200)])
    end = btc[-1][0]
    base = {
        "WALCL": (7_000_000, 0.002), "WTREGEN": (800_000, 0.02), "RRPONTSYD": (200, 0.05), "SOFR": (3.9, 0.002),
        "IORB": (3.9, 0.0), "DGS2": (4.1, 0.01), "DGS10": (4.9, 0.008), "DGS30": (5.1, 0.007),
        "IRLTLT01JPM156N": (1.6, 0.02), "DEXJPUS": (150, 0.006), "BAMLH0A0HYM2": (3.6, 0.015),
        "BAMLH0A3HYC": (9.5, 0.015), "VIXCLS": (20, 0.05), "SP500": (7200, 0.01), "NASDAQCOM": (23000, 0.013), "M2SL": (22000, 0.003),
    }
    for i, (sid, (p0, vol)) in enumerate(base.items()):
        series = (fred_overrides or {}).get(sid) or [(d, p) for d, p in random_walk(end - timedelta(days=1500), 1500, p0, vol, 100 + i)
                                                     if d.weekday() < 5]
        if sid in ("WALCL", "WTREGEN"):
            series = [(d, p) for d, p in series if d.weekday() == 2]
        if sid in ("IRLTLT01JPM156N", "M2SL"):
            series = [(d, p) for d, p in series if d.day == 1]
        with (data / "fred" / f"{sid}.csv").open("w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["date", "value"])
            for d, p in series:
                w.writerow([d.isoformat(), p])
    manifest = {}
    for sid in base:
        manifest[f"fred:{sid}"] = {"retrieved_at": now.isoformat().replace("+00:00", "Z"), "status": "ok", "error": None}
    manifest["coinmetrics:btc"] = {"retrieved_at": now.isoformat().replace("+00:00", "Z"), "status": "ok", "error": None}
    sources.save_manifest(manifest, data)
    if pengu:
        with (data / "coingecko" / "pudgy-penguins-daily.csv").open("w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["date", "price", "volume", "market_cap"])
            for d, p in pengu:
                w.writerow([d.isoformat(), p, 5e7, p * 6.3e10])
        btc_cg = [(d, p) for d, p in btc if d >= pengu[0][0]]
        with (data / "coingecko" / "bitcoin-daily.csv").open("w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["date", "price", "volume", "market_cap"])
            for k, (d, p) in enumerate(btc_cg):
                w.writerow([d.isoformat(), p, 3e10 * (1 + 0.3 * math.sin(k / 15)), p * 2e7])
        stamp = now.isoformat().replace("+00:00", "Z")
        markets = [
            {"id": "bitcoin", "symbol": "btc", "name": "Bitcoin", "current_price": btc[-1][1], "last_updated": stamp,
             "market_cap": btc[-1][1] * 2e7, "total_volume": 3e10},
            {"id": "pudgy-penguins", "symbol": "pengu", "name": "Pudgy Penguins", "current_price": pengu[-1][1], "last_updated": stamp,
             "circulating_supply": 6.3e10, "total_supply": 8.8e10, "max_supply": 8.8888888888e10, "market_cap": pengu[-1][1] * 6.3e10,
             "total_volume": 5e7, "ath": 0.0685, "ath_date": "2025-07-28T00:00:00Z", "ath_change_percentage": -95.0},
            {"id": "dogecoin", "symbol": "doge", "name": "Dogecoin", "market_cap": 2e10, "fully_diluted_valuation": 2e10,
             "total_volume": 1e9, "ath_change_percentage": -80},
        ]
        (data / "coingecko" / "markets.json").write_text(json.dumps(markets))
    return data


def emily_snapshot(now: datetime, btc_price: float) -> dict:
    stamp = now.isoformat().replace("+00:00", "Z")
    return {
        "schema_version": 2, "updated_at": stamp, "source_updated_at": stamp, "quality": "DQ-A", "decision": "DEFENSIVE",
        "headline": "Test", "summary": "Test",
        "scores": {"rotation": 58, "vulnerability": 43, "vulnerability_band": "Yellow", "active": 34, "active_band": "Yellow"},
        "crypto": {"btc_price_usd": btc_price, "btc_change_7d_pct": -8.8},
        "sentiment": {"value": 5, "classification": "Extreme Fear", "timestamp": stamp},
        "derivatives": {"funding_8h_pct": 0.0005, "funding_timestamp": stamp, "oi_change_7d_pct": -28.8, "oi_timestamp": stamp},
        "aggregated_derivatives": {"btc_weighted_funding_pct": -0.0007, "global_liquidations_24h_usd": 3.6e8, "updated_at": stamp},
        "stablecoins": {"supply_usd": 2.82e11, "change_7d_pct": 0.66},
        "macro": {"dollar": {"date": (now.date() - timedelta(days=2)).isoformat(), "value": 124.6, "change_5obs_pct": 0.48},
                  "oil": {"date": (now.date() - timedelta(days=2)).isoformat(), "value": 84.2}},
        "equity_rates": {"score": 31, "nasdaq_vs_sp500_5obs_pp": -3.9},
        "corporate_treasuries": {"total_holdings_btc": 1365630.0, "top_holder_share_pct": 62.46},
        "model": {"active_components": [{"name": "Forced deleveraging", "risk": 90, "weight": 10}]},
    }


def write_public_dir(root: Path, now: datetime, btc_price: float) -> Path:
    pub = root / "public"
    pub.mkdir(parents=True, exist_ok=True)
    (pub / "emily-live.js").write_text("window.EMILY_LIVE=" + json.dumps(emily_snapshot(now, btc_price)) + ";\n")
    (pub / "emily-research-ledger.js").write_text("window.EMILY_RESEARCH_LEDGER={\"hypotheses\":[{\"id\":\"h1\",\"title\":\"Test\",\"registered\":\"2026-10-05\"}]};\n")
    return pub
