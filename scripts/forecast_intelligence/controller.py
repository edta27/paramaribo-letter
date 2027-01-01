"""Controller workflow: evidence → regimes → liquidity → price/timing → Challenger → Controller → ledger → scoring.

The Controller owns synthesis. It cannot issue forecasts when the reference price fails
verification, and it must record a disposition for every Challenger finding before issuing.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Sequence

from . import MODEL_VERSION
from . import challenger, crypto_stress, evidence, forecast, history, ledger, liquidity, regime, scoring, sources
from .common import (ASSETS_PATH, DATA_DIR, HYPOTHESES_PATH, INSTITUTIONS_PATH, LEDGER_PATH, OUTPUT_PATH, PUBLIC,
                     PUBLIC_LEDGER_PATH, RESEARCH, Observation, canonical_json, iso, iso_week_id, parse_day,
                     parse_time, read_js_assignment, round_sig, sha256_hex, utcnow)

NON_NEGOTIABLES = [
    "No market data is fabricated; a missing value stays missing and lowers coverage.",
    "No citation is fabricated; every observation links to its source and timestamp.",
    "Hypotheses are never treated as verified facts or counted as evidence.",
    "Vulnerability and liquidity scores are indices, never crash probabilities.",
    "Evidence is not forced to fit a thesis; the Challenger's contrary case is always published.",
    "Unsuccessful forecasts are never removed; the ledger is append-only and hash-chained.",
    "Conditional ranges and unconditional probabilities are labelled and kept separate.",
    "No API keys or credentials are stored or exposed; every source used is public.",
    "No trades are executed. This is educational research, not advice.",
    "Production changes only after the owner approves a merge to main.",
]
ASSUMPTIONS = [
    {"text": "Price paths are modelled without drift, so the models carry no directional view.", "basis": "assumption"},
    {"text": "Volatility over the window resembles the blended 30/90/365-day realized volatility (FI-LN-1).", "basis": "assumption"},
    {"text": "Past volatility-scaled windows since 2011 are representative of the next window (FI-FHS-1).", "basis": "assumption"},
    {"text": "Events are defined on daily UTC closes; intraday extremes do not count.", "basis": "definition"},
]
STRUCTURAL_NOTES_STATIC = [
    "US spot bitcoin ETFs have traded since January 2024; no earlier cycle had that channel for flows.",
]


# ----------------------------------------------------------------------------- inputs
def _load_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def legacy_ledger(path: Path, now: datetime) -> dict[str, Any]:
    if not path.exists():
        return {"rows": [], "count": 0, "expired_unreviewed": 0, "resolved": 0,
                "why_not_scored": "No legacy council ledger file was found.", "source": str(path.name)}
    rows = []
    with path.open(encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            expires = parse_time(r.get("expires_at"))
            rows.append({
                "forecast_id": r.get("forecast_id"), "created_at": r.get("created_at"), "expires_at": r.get("expires_at"),
                "asset": r.get("asset"), "base_scenario": r.get("base_scenario"),
                "base_probability": r.get("base_probability"), "bull_probability": r.get("bull_probability"),
                "bear_probability": r.get("bear_probability"), "invalidation": r.get("invalidation"),
                "actual_outcome": r.get("actual_outcome") or None,
                "status": ("resolved manually" if r.get("actual_outcome") else
                           "expired: awaiting manual review" if expires and expires < now else "open"),
            })
    expired = sum(1 for r in rows if r["status"].startswith("expired"))
    return {"rows": rows, "count": len(rows), "expired_unreviewed": expired,
            "resolved": sum(1 for r in rows if r["actual_outcome"]),
            "why_not_scored": ("Legacy council records define their scenarios and invalidations in prose (for example "
                               "'two Daily closes above $86k with ETF persistence'). Scoring them needs the manual review in "
                               "prompts/review-forecast.md; the Forecast Intelligence ledger does not reinterpret them."),
            "source": "research/forecast-ledger.csv (unchanged)"}


# ----------------------------------------------------------------------------- feature helpers
def systemic_snapshot(sp, manifest, registry):
    """Use cached closes only for the monitor. Never change regime or ledger inputs."""
    out = {"registry": registry, "equity": None}
    meta = manifest.get("fred:SP500") or {}
    if len(sp) < 252 or meta.get("status") != "ok" or meta.get("error"):
        return out
    window = sp[-252:]
    day, last = window[-1]
    if meta.get("last") != iso(day) or any(not math.isfinite(v) or v <= 0 for _, v in window):
        return out
    if any(a[0] >= b[0] for a, b in zip(window, window[1:])) or (day - window[0][0]).days > 390:
        return out
    peak_day, high = max(window, key=lambda item: item[1])
    out["equity"] = {"date": iso(day), "close": last, "peak": high, "peak_date": iso(peak_day),
                     "drawdown_pct": round((1 - last / high) * 100, 8)}
    return out


def _sp_features(sp: Sequence[tuple[date, float]]) -> dict[str, Any]:
    if len(sp) < 260:
        return {}
    vals = [v for _, v in sp]
    s200 = history.sma(vals, 200)
    last = vals[-1]
    high_252 = max(vals[-252:])
    worst_120 = min(v / max(vals[max(0, i - 252):i + 1]) - 1 for i, v in enumerate(vals) if i >= len(vals) - 120) * 100
    below = any(vals[i] < s200[i] for i in range(len(vals) - 60, len(vals)) if s200[i] is not None)
    return {
        "sp_vs_sma200_pct": (last / s200[-1] - 1) * 100 if s200[-1] else None,
        "sp_drawdown_pct": (last / high_252 - 1) * 100,
        "sp_5obs_pct": (last / vals[-6] - 1) * 100,
        "sp_20obs_pct": (last / vals[-21] - 1) * 100,
        "sp_reclaimed_sma200": bool(s200[-1] and last > s200[-1] and below),
        "sp_worst_dd_120d_pct": worst_120,
        "sp_as_of": iso(sp[-1][0]),
    }


def _usable(index: dict[str, dict[str, Any]], rid: str) -> bool:
    rec = index.get(rid)
    return bool(rec) and rec["freshness"] in ("fresh", "delayed", "static") and rec.get("corroboration") != "conflict"


def _model_touch_factory(series_by_asset: dict[str, Sequence[tuple[date, float]]]):
    cache: dict[str, Any] = {}

    def touch(asset: str, level: float, days: int) -> dict[str, Any] | None:
        s = series_by_asset.get(asset) or []
        if len(s) < 150 or days <= 0:
            return None
        if asset not in cache:
            pm = forecast.PriceModels(s)
            cache[asset] = (pm, pm.blended_sigma(pm.n - 1))
        pm, sigma = cache[asset]
        if sigma is None:
            return None
        return {"probability": pm.ln_touch(pm.prices[-1], level, sigma, days), "horizon_days": days, "model": "FI-LN-1",
                "as_of": iso(pm.dates[-1]), "kind": "model-implied, uncalibrated; shown for comparison only"}
    return touch


# ----------------------------------------------------------------------------- dispositions
def dispose(finding: dict[str, Any]) -> dict[str, Any]:
    cat, sev = finding["category"], finding["severity"]
    if cat == "data_integrity" and sev == "high":
        d, action = "accepted", "New forecasts withheld until the reference price verifies."
    elif cat == "data_integrity":
        d, action = "accepted", "Confidence lowered; the affected inputs are marked provisional."
    elif cat == "contradictory_evidence":
        d, action = "accepted", "Contrary evidence is printed in the executive assessment."
    elif cat == "confirmation_bias":
        d, action = "accepted", "The strongest contrary observations were added to the cited evidence."
    elif cat == "historical_analogy":
        d, action = "accepted", "Cycle analogs are shown as descriptive markers only, never as a clock or a floor."
    elif cat == "unsupported_assumption":
        d, action = "accepted", "Model assumptions are printed beside the probabilities."
    elif cat == "alternative_model":
        d, action = ("recorded as unresolved disagreement",
                     "Published probabilities unchanged under the v1 policy (weights change only with a version bump); "
                     "the analog estimate is attached to each affected forecast and confidence is lowered.")
    elif cat == "excessive_bias":
        d, action = "recorded as unresolved disagreement", "Confidence lowered; the skew is reviewed at the next model version."
    elif cat == "failure_conditions":
        d, action = "accepted", "Added to the invalidation conditions."
    elif cat == "counter_thesis":
        d, action = "recorded", "Shown beside the base scenario."
    else:
        d, action = "recorded", "No policy for this category; kept visible."
    return {"finding_id": finding["id"], "decision": d, "action": action}


def confidence_grade(data_quality: str, findings: Sequence[dict[str, Any]], blocked: bool) -> str:
    if blocked:
        return "D"
    grade = {"A": 0, "B": 1, "C": 2, "D": 3}.get(data_quality, 3)
    grade += sum(1 for f in findings if f["severity"] == "high")
    if sum(1 for f in findings if f["severity"] == "medium" and f["category"] in ("alternative_model", "excessive_bias", "data_integrity")):
        grade += 1
    return "ABCD"[min(3, grade)]


# ----------------------------------------------------------------------------- main pipeline
def run(now: datetime | None = None, offline: bool = False, publish: bool = False, fetch: Any = None,
        public_dir: Path = PUBLIC, research_dir: Path = RESEARCH, data_dir: Path = DATA_DIR,
        ledger_path: Path = LEDGER_PATH, skip_backtest: bool = False) -> dict[str, Any]:
    now = (now or utcnow()).replace(microsecond=0)
    emily = read_js_assignment(public_dir / "emily-live.js")
    if not emily:
        raise RuntimeError("Emily's snapshot (public/emily-live.js) is missing or unreadable; nothing is published.")
    research_ledger = read_js_assignment(public_dir / "emily-research-ledger.js") or {}
    assets_cfg = _load_json(ASSETS_PATH, {}).get("assets", {})
    hyps = _load_json(HYPOTHESES_PATH, {}).get("hypotheses", [])
    institutions = _load_json(INSTITUTIONS_PATH, {}).get("entries", [])

    manifest = sources.load_manifest(data_dir) if offline else sources.refresh(assets_cfg, now, data_dir, fetch=fetch)
    # Policy-rate series such as IORB carry values dated ahead of today; nothing dated after the run is used.
    fred = {sid: [(d, v) for d, v in rows if d <= now.date()] for sid, rows in sources.load_fred(data_dir).items()}
    btc, mvrv = sources.load_btc(data_dir)
    markets = {m.get("id"): m for m in (sources.load_json("coingecko/markets.json", data_dir) or [])}
    depth = sources.load_json("okx-depth.json", data_dir) or {}
    holders = sources.load_json("solana-holders.json", data_dir) or {}
    farside = sources.load_farside(research_dir)
    cg = {sym: sources.load_coingecko_daily(cfg["coingecko_id"], data_dir) for sym, cfg in assets_cfg.items() if cfg.get("coingecko_id")}
    pengu = (cg.get("PENGU") or {}).get("price") or []

    # ---------------- observations
    obs: list[Observation] = []
    crypto = emily.get("crypto") or {}
    agg = emily.get("aggregated_derivatives") or {}
    deriv = emily.get("derivatives") or {}
    fgi = emily.get("sentiment") or {}
    stable = emily.get("stablecoins") or {}
    scores = emily.get("scores") or {}
    macro = emily.get("macro") or {}
    e_at = emily.get("updated_at")
    obs += [
        Observation("emily:btc_price", "btc_price_usd", "BTC price (CoinPaprika via Emily)", crypto.get("btc_price_usd"), "USD",
                    "coinpaprika", emily.get("source_updated_at"), e_at, cadence="crypto_24x7", family="btc_price"),
        Observation("emily:funding", "btc_funding_pct", "BTC cross-venue funding (per 8h)", agg.get("btc_weighted_funding_pct"), "%",
                    "cmc_derivatives", agg.get("updated_at"), e_at, cadence="crypto_24x7", family="leverage"),
        Observation("emily:okx_funding", "btc_okx_funding_pct", "BTC funding, OKX perpetual (per 8h)", deriv.get("funding_8h_pct"), "%",
                    "okx", deriv.get("funding_timestamp"), e_at, cadence="crypto_24x7", family="leverage"),
        Observation("emily:oi", "btc_oi_change_7d_pct", "BTC open interest, 7-day change (OKX)", deriv.get("oi_change_7d_pct"), "%",
                    "okx", deriv.get("oi_timestamp"), e_at, cadence="crypto_24x7", family="leverage"),
        Observation("emily:liquidations", "liquidations_24h_usd", "Global liquidations, 24h", agg.get("global_liquidations_24h_usd"), "USD",
                    "cmc_derivatives", agg.get("updated_at"), e_at, cadence="crypto_24x7", family="leverage"),
        Observation("emily:sentiment", "fear_greed", "Fear & Greed index", fgi.get("value"), "index", "alternative_me",
                    fgi.get("timestamp"), e_at, cadence="crypto_24x7", family="sentiment"),
        Observation("emily:stablecoins", "stablecoin_supply_usd", "USD stablecoin supply", stable.get("supply_usd"), "USD", "defillama",
                    e_at, e_at, cadence="crypto_24x7", family="crypto_liquidity", required=True,
                    note="DefiLlama gives no source timestamp; Emily's snapshot time is used."),
        Observation("emily:vulnerability", "emily_vulnerability", "Emily panic vulnerability", scores.get("vulnerability"), "index 0–100",
                    "emily_engine", e_at, e_at, kind="derived", cadence="crypto_24x7", family="emily_meters", required=True,
                    derived_from=["emily:btc_price", "emily:funding", "emily:stablecoins"]),
        Observation("emily:active", "emily_active", "Emily active panic", scores.get("active"), "index 0–100", "emily_engine",
                    e_at, e_at, kind="derived", cadence="crypto_24x7", family="emily_meters", required=True,
                    derived_from=["emily:btc_price", "emily:liquidations"]),
    ]
    for key, metric, label, cadence in (("oil", "wti", "WTI oil (Emily)", "daily_trading"),
                                         ("dollar", "dollar_broad", "Broad dollar index (Emily; H.10 weekly release)", "daily_lagged")):
        m = macro.get(key) or {}
        obs.append(Observation(f"emily:{key}", metric, label, m.get("value"), "index" if key == "dollar" else "USD", "fred",
                               m.get("date"), e_at, cadence=cadence, family="macro"))
    btc_daily_cg = dict((cg.get("BTC") or {}).get("price") or [])
    if btc:
        last_day, last_px = btc[-1]
        close_at = sources.coinmetrics_observed_at(last_day)
        obs.append(Observation("coinmetrics:btc_close", "btc_daily_close_usd", "BTC daily close (Coin Metrics reference rate)", last_px, "USD",
                               "coinmetrics", close_at, (manifest.get("coinmetrics:btc") or {}).get("retrieved_at"),
                               cadence="crypto_24x7", family="btc_price", required=True,
                               url="https://docs.coinmetrics.io/api/v4/"))
        # Same UTC day only. A later live print is not a substitute for this close.
        cg_close = btc_daily_cg.get(last_day)
        obs.append(Observation("coingecko:btc_daily", "btc_daily_close_usd", "BTC daily close (CoinGecko 00:00 UTC)",
                               cg_close, "USD", "coingecko", close_at if cg_close is not None else None,
                               (manifest.get("coingecko:bitcoin") or {}).get("retrieved_at"),
                               cadence="crypto_24x7", family="btc_price",
                               note=None if cg_close is not None else f"no CoinGecko daily close for {iso(last_day)}"))
    else:
        obs.append(Observation("coinmetrics:btc_close", "btc_daily_close_usd", "BTC daily close (Coin Metrics reference rate)", None, "USD",
                               "coinmetrics", None, None, cadence="crypto_24x7", family="btc_price", required=True,
                               note=(manifest.get("coinmetrics:btc") or {}).get("error") or "not fetched yet"))
        obs.append(Observation("coingecko:btc_daily", "btc_daily_close_usd", "BTC daily close (CoinGecko 00:00 UTC)",
                               None, "USD", "coingecko", None, None, cadence="crypto_24x7", family="btc_price",
                               note="Coin Metrics BTC series missing; daily close corroboration withheld"))
    if mvrv:
        obs.append(Observation("coinmetrics:mvrv", "btc_mvrv", "BTC MVRV (Coin Metrics)", mvrv[-1][1], "ratio", "coinmetrics",
                               sources.coinmetrics_observed_at(mvrv[-1][0]), None, cadence="crypto_24x7", family="valuation"))
    for sym, cfg in assets_cfg.items():
        m = markets.get(cfg.get("coingecko_id"))
        metric = f"{sym.lower()}_price_usd"
        obs.append(Observation(f"coingecko:{sym.lower()}", metric, f"{sym} price (CoinGecko)", (m or {}).get("current_price"), "USD",
                               "coingecko", (m or {}).get("last_updated"), (manifest.get("coingecko:markets") or {}).get("retrieved_at"),
                               cadence="crypto_24x7", family=f"{sym.lower()}_price",
                               required=(sym == "PENGU")))
        d = depth.get(sym) or {}
        if d.get("mid"):
            obs.append(Observation(f"okx:{sym.lower()}_mid", metric, f"{sym} mid price (OKX order book)", d["mid"], "USD", "okx",
                                   d.get("as_of"), d.get("as_of"), cadence="crypto_24x7", family=f"{sym.lower()}_price"))
    if pengu:
        obs.append(Observation("coingecko:pengu_daily", "pengu_daily_close_usd", "PENGU daily close (CoinGecko 00:00 UTC)", pengu[-1][1], "USD",
                               "coingecko", sources.coinmetrics_observed_at(pengu[-1][0]), None, cadence="crypto_24x7",
                               family="pengu_price"))
    for h in (research_ledger.get("hypotheses") or []):
        obs.append(Observation(f"hypothesis:{h.get('id')}", "hypothesis", h.get("title", ""), 1.0, "", "repo_hypothesis",
                               h.get("registered"), None, kind="hypothesis", cadence="static", family="hypotheses",
                               note=h.get("status")))
    for h in hyps:
        obs.append(Observation(f"hypothesis:{h['id']}", "hypothesis", h.get("text") or h["id"], 1.0, "", "repo_hypothesis",
                               h.get("registered"), None, kind="hypothesis", cadence="static", family="hypotheses"))

    liq = liquidity.analyze(fred, emily, farside, depth.get("BTC"), manifest, now)
    obs += liq["observations"]
    for o in obs:
        if o.id in ("fred:BAMLH0A0HYM2", "fred:VIXCLS", "fred:DGS10", "fred:SP500"):
            o.required = True

    corr_series = {}
    cutoff = (now - timedelta(days=200)).date()
    for name, sid in (("hy_oas", "BAMLH0A0HYM2"), ("ccc_oas", "BAMLH0A3HYC"), ("vix", "VIXCLS"), ("sp500", "SP500"),
                      ("nasdaq", "NASDAQCOM"), ("ust_10y", "DGS10"), ("ust_2y", "DGS2"), ("usd_jpy", "DEXJPUS")):
        corr_series[name] = [(d.isoformat(), v) for d, v in fred.get(sid, []) if d >= cutoff]
    corr_series["btc"] = [(d.isoformat(), v) for d, v in btc if d >= cutoff]
    report = evidence.verify(obs, now, corr_series)
    index = evidence.record_index(report)

    # ---------------- history, technicals, correlations, crises
    cycles = history.cycle_analysis(btc) if len(btc) >= 400 else {"available": False, "reason": "BTC daily history not fetched yet"}
    tech = history.technical_state(btc) if len(btc) >= 210 else {"available": False, "reason": "BTC daily history not fetched yet"}
    btc_vol = (cg.get("BTC") or {}).get("volume") or []
    vol_div = history.volume_divergence(btc, btc_vol) if btc and btc_vol else {"available": False, "reason": "volume series not fetched"}
    correlations = history.cross_asset_correlations(btc, {
        "sp500": {"series": fred.get("SP500", []), "label": "S&P 500"},
        "nasdaq": {"series": fred.get("NASDAQCOM", []), "label": "Nasdaq Composite"},
        "hy_oas": {"series": fred.get("BAMLH0A0HYM2", []), "label": "HY OAS (changes)", "level": True},
        "vix": {"series": fred.get("VIXCLS", []), "label": "VIX (changes)", "level": True},
        "usd_jpy": {"series": fred.get("DEXJPUS", []), "label": "USD/JPY"},
        "pengu": {"series": pengu, "label": "PENGU"},
    }) if btc else []
    crises = history.crisis_windows({"btc": btc, "sp500": fred.get("SP500", []), "hy_oas": fred.get("BAMLH0A0HYM2", []),
                                     "vix": fred.get("VIXCLS", [])})

    # ---------------- regime features (stale inputs never drive a regime)
    lst = liq["stats"]
    ls = liq["scores"]

    def val(rid: str, value: Any) -> Any:
        return value if _usable(index, rid) else None

    credit_vals = [x for x in (ls["credit_level"]["score"], ls["credit_funding_velocity"]["score"]) if x is not None]
    forced = next((c["risk"] for c in (emily.get("model") or {}).get("active_components", []) if c.get("name") == "Forced deleveraging"), None)
    farside_5 = liquidity.farside_flows(farside).get("sum_5_sessions_usd_m")
    btc_features = {
        "fear_greed": val("emily:sentiment", fgi.get("value")),
        "funding_pct": val("emily:funding", agg.get("btc_weighted_funding_pct")),
        "oi_change_7d_pct": val("emily:oi", deriv.get("oi_change_7d_pct")),
        "stablecoin_7d_pct": val("emily:stablecoins", stable.get("change_7d_pct")),
        "liquidity_tightness": ls["liquidity_tightness"]["score"],
        "credit_velocity": ls["credit_funding_velocity"]["score"],
        "credit_worst": max(credit_vals) if credit_vals else None,
        "hy_change_bp": (lst.get("hy_oas") or {}).get("change"),
        "dollar_5obs_pct": val("emily:dollar", (macro.get("dollar") or {}).get("change_5obs_pct")),
        "etf_5d_usd_m": val("farside:btc_etf_total", farside_5),
        "emily_forced_deleveraging": val("emily:active", forced),
        "emily_active": val("emily:active", scores.get("active")),
        "mvrv": val("coinmetrics:mvrv", mvrv[-1][1] if mvrv else None),
        "momentum_7d_pct": crypto.get("btc_change_7d_pct") if not tech.get("available") else None,
    }
    if tech.get("available") and _usable(index, "coinmetrics:btc_close"):
        btc_features.update({k: tech.get(k) for k in ("drawdown_from_ath_pct", "price_vs_sma200_pct", "sma200_slope_20d_pct",
                                                       "momentum_7d_pct", "momentum_30d_pct", "momentum_90d_pct", "rsi14",
                                                       "vol30", "vol90", "rebound_from_90d_low_pct", "sma50_vs_sma200_pct")})
        btc_features["sma50_gap_pct"] = (tech["price"] / tech["sma50"] - 1) * 100 if tech.get("sma50") else None
        btc_features["reclaimed_sma200"] = tech.get("reclaimed_sma200_last_60d")
    sp_f = _sp_features(fred.get("SP500", [])) if _usable(index, "fred:SP500") else {}
    vix_now = (lst.get("vix") or {}).get("latest") if _usable(index, "fred:VIXCLS") else (macro.get("vix") or {}).get("value")
    eq_rates = emily.get("equity_rates") or {}
    equity_features = {
        **{k: v for k, v in sp_f.items() if k != "sp_as_of"},
        "sp_5obs_pct": sp_f.get("sp_5obs_pct", (macro.get("sp500") or {}).get("change_5obs_pct")),
        "vix": vix_now,
        "vix_5obs_pct": (macro.get("vix") or {}).get("change_5obs_pct"),
        "nasdaq_vs_sp_pp": eq_rates.get("nasdaq_vs_sp500_5obs_pp"),
        "equity_rates": eq_rates.get("score"),
        "ust_10y": (lst.get("ust_10y") or {}).get("latest") or (macro.get("ten_year") or {}).get("value"),
        "ust_10y_change_bp": (lst.get("ust_10y") or {}).get("change"),
        "liquidity_tightness": ls["liquidity_tightness"]["score"],
        "dollar_5obs_pct": btc_features["dollar_5obs_pct"],
        "credit_worst": btc_features["credit_worst"],
        "hy_change_bp": btc_features["hy_change_bp"],
    }
    credit_features = {
        "hy": (lst.get("hy_oas") or {}).get("latest") or (macro.get("hy") or {}).get("value"),
        "hy_pct_1y": (lst.get("hy_oas") or {}).get("percentile_1y"),
        "hy_change_bp": (lst.get("hy_oas") or {}).get("change"),
        "ccc": (lst.get("ccc_oas") or {}).get("latest"),
        "ccc_change_bp": (lst.get("ccc_oas") or {}).get("change"),
        "ccc_hy_change_bp": (lst.get("ccc_minus_hy") or {}).get("change"),
        "sofr_iorb_bp": (lst.get("sofr_iorb") or {}).get("latest"),
        "liquidity_tightness": ls["liquidity_tightness"]["score"],
        "vix": vix_now,
    }
    regimes = regime.detect({"btc": btc_features, "equities": equity_features, "credit": credit_features}, scores)
    btc_regime = regimes["markets"]["btc"]

    # ---------------- price and timing engines
    fc: dict[str, Any] = {}
    fc["BTC"] = forecast.forecast_asset(btc, "BTC", fhs_start=date(2011, 1, 1), price_source="coinmetrics:PriceUSD") if btc else \
        {"available": False, "reason": "BTC daily history not fetched yet"}
    fc["PENGU"] = forecast.forecast_asset(pengu, "PENGU", price_source="coingecko:market_chart", min_fhs_windows=120) if pengu else \
        {"available": False, "reason": "PENGU daily history not fetched yet"}

    # ---------------- crypto valuation and stress
    model_touch = _model_touch_factory({"BTC": btc, "PENGU": pengu})
    crypto_out: dict[str, Any] = {"assets": {}}
    btc_pm = forecast.PriceModels(btc, fhs_start=date(2011, 1, 1)) if len(btc) >= 400 else None

    def btc_reach(level: float) -> float | None:
        if not btc_pm:
            return None
        t = btc_pm.n - 1
        sigma = btc_pm.blended_sigma(t)
        p_ln = btc_pm.ln_touch(btc_pm.prices[t], level, sigma, 90)
        p_fhs, n = btc_pm.fhs_touch(t, 90, level)
        return (p_ln + p_fhs) / 2 if p_fhs is not None else p_ln

    for sym, cfg in assets_cfg.items():
        if cfg.get("role") != "stress_tested":
            continue
        series = (cg.get(sym) or {}).get("price") or []
        val_out = crypto_stress.valuation(cfg, markets.get(cfg.get("coingecko_id")), series, btc, depth.get(sym), holders.get(sym),
                                          [markets[c] for c in cfg.get("comparables", []) if c in markets], now.date())
        params = crypto_stress.stress_params(series, btc)
        matrix = None
        if params.get("available"):
            bd = dict(btc)
            common = [d for d, _ in series if d in bd]
            if common:
                last = common[-1]
                x0, b0 = dict(series)[last], bd[last]
                extra = [h["condition"]["level"] for h in hyps if h["asset"] == sym and h["type"] == "conditional_range"]
                matrix = crypto_stress.stress_matrix(params, x0, b0, extra, btc_reach if btc_pm else None)
                matrix["reference"]["date"] = iso(last)
        crypto_out["assets"][sym] = {"valuation": val_out, "stress_params": params, "stress_matrix": matrix,
                                     "unconditional_forecast_ref": "forecasts." + sym}
    spot = {"BTC": (markets.get("bitcoin") or {}).get("current_price") or crypto.get("btc_price_usd"),
            "PENGU": (markets.get("pudgy-penguins") or {}).get("current_price")}
    crypto_out["hypotheses"] = crypto_stress.evaluate_hypotheses(hyps, {"PENGU": pengu, "BTC": btc}, spot, now, model_touch)
    crypto_out["conditions"] = {k: {"label": v["label"], "meaning": v["meaning"], "band": list(v["band"])}
                                for k, v in crypto_stress.LIQUIDITY_CONDITIONS.items()}

    # ---------------- Controller draft → Challenger → dispositions
    ref_check = evidence.reference_check(report, "coinmetrics:btc_close", require_peer=True)
    tech_ind = {"rsi14": tech.get("rsi14")} if tech.get("available") else {}
    indicators = {"fear_greed": btc_features["fear_greed"], "mvrv": btc_features["mvrv"], "funding_pct": btc_features["funding_pct"],
                  "oi_change_7d_pct": btc_features["oi_change_7d_pct"], "stablecoin_7d_pct": btc_features["stablecoin_7d_pct"],
                  "liquidity_tightness": btc_features["liquidity_tightness"], "credit_velocity": btc_features["credit_velocity"], **tech_ind}
    thesis_cites = ["coinmetrics:btc_close", "emily:vulnerability", "emily:active"]
    if btc_regime.get("primary") in ("forced_deleveraging", "capitulation"):
        thesis_cites += ["emily:oi", "emily:liquidations"]
    structural = list(STRUCTURAL_NOTES_STATIC)
    treasury = emily.get("corporate_treasuries") or {}
    if treasury.get("total_holdings_btc") and treasury.get("top_holder_share_pct"):
        structural.append(f"Reported public-company holdings total {treasury['total_holdings_btc']:,.0f} BTC, "
                          f"{treasury['top_holder_share_pct']:.0f}% of it at one company (CoinMarketCap treasury table via Emily; secondary data).")
    draft = {
        "thesis": {"primary_regime": btc_regime.get("primary"), "label": btc_regime.get("label"), "evidence_ids": thesis_cites},
        "events": [{k: e[k] for k in ("event_key", "probability", "level_ratio", "direction", "horizon_days")}
                   for e in (fc["BTC"].get("events") or [])],
        "assumptions": ASSUMPTIONS,
        "reference_check": ref_check if fc["BTC"].get("available") else {"ok": False, "reason": fc["BTC"].get("reason")},
    }
    packet = json.loads(json.dumps({
        "as_of": iso(now), "asset": "BTC",
        "series": [[iso(d), p] for d, p in btc],
        "indicators": indicators,
        "cycle": {"stats": cycles.get("stats"), "current": cycles.get("current")} if cycles.get("available") else {},
        "stale_required": [r["id"] for r in report["records"] if r.get("required") and r["freshness"] in ("stale", "missing")],
        "structural_notes": structural,
    }))
    review = challenger.review(packet, json.loads(json.dumps(draft)))
    dispositions = [dispose(f) for f in review["findings"]]
    if len(dispositions) != len(review["findings"]):
        raise RuntimeError("Controller must dispose of every Challenger finding before issuing")
    blocked = any(f["category"] == "data_integrity" and f["severity"] == "high" for f in review["findings"])
    for f in review["findings"]:
        if f["category"] == "confirmation_bias":
            contrary = next((x for x in review["findings"] if x["category"] == "contradictory_evidence"), None)
            if contrary:
                for c in challenger.contrary_signals(review["thesis_direction_challenged"], indicators):
                    if c["id"] not in thesis_cites:
                        thesis_cites.append(c["id"])
    grade = confidence_grade(report["data_quality"], review["findings"], blocked)
    alt_by_event = {a["event_key"]: a for a in review.get("alternatives", [])}
    for e in fc["BTC"].get("events") or []:
        a = alt_by_event.get(e["event_key"])
        if a:
            e["challenger_analog"] = {"probability": a["analog"], "windows": a["windows"], "episodes": a["episodes"],
                                      "material_disagreement": abs(a["gap"]) >= 0.10}

    # ---------------- scenarios with evidence and invalidation
    scenarios = []
    btc_fc = fc["BTC"]
    if btc_fc.get("available"):
        sma200 = tech.get("sma200") if tech.get("available") else None
        met = {r["regime"]: [c["condition"] for c in r["conditions"] if c["status"] == "met"] for r in btc_regime["regimes"]}
        contrary_txt = [c["text"] for c in challenger.contrary_signals("bearish", indicators)]
        for band in btc_fc["scenarios"]:
            ev, inv = [], []
            lo, hi = band["low"], band["high"]
            if band["id"] == "bullish":
                ev = contrary_txt[:3] + [f"Recovery conditions met: {', '.join(met.get('recovery') or ['none'])}"]
                inv = [f"Fails if BTC closes below the base band's floor (${btc_fc['scenarios'][1]['low']:,.0f}) on the 90-day horizon."]
                if sma200:
                    inv.append(f"Gains weight only with a daily close back above the 200-day average (${sma200:,.0f}) and growing stablecoin supply.")
            elif band["id"] == "base":
                ev = [f"Middle of the ensemble distribution; BTC regime reads '{btc_regime['label']}'.",
                      f"Blended annualized volatility {btc_fc['sigma_annualized_blended'] * 100:.0f}%."]
                inv = [f"Fails if the 90-day close is outside ${lo:,.0f}–${hi:,.0f}.",
                       "Weakens early if credit velocity and Emily's active panic both reach 60."]
            elif band["id"] in ("bearish", "severe_stress"):
                ev = ([f"Forced-deleveraging conditions met: {', '.join(met.get('forced_deleveraging') or ['none'])}"] +
                      [f"Capitulation conditions met: {', '.join(met.get('capitulation') or ['none'])}"] +
                      [f"Liquidity tightness {ls['liquidity_tightness']['score']}/100 · credit velocity {ls['credit_funding_velocity']['score']}/100 (indices, not probabilities)."])
                inv = [f"Fails if the 90-day close is above ${hi:,.0f}.",
                       "Fails early if BTC reclaims its 50-day average while funding normalizes and stablecoin supply grows."]
            else:
                analogs = (cycles.get("current") or {}).get("analog_trough_levels") or []
                ev = [f"{a['cycle']} depth ({a['drawdown_pct']:.0f}%) applied to this cycle's peak: ${a['level']:,.0f}" +
                      (" (already breached)" if a["already_breached"] else "") for a in analogs] or ["No completed cycle analogs available."]
                ev.append("Historical depths are descriptive markers, not floors.")
                inv = [f"Fails if the 90-day close is above ${hi:,.0f}."]
            scenarios.append({**band, "asset": "BTC", "as_of": btc_fc["as_of"], "evidence": ev, "invalidation": inv})

    invalidation = []
    if btc_fc.get("available"):
        invalidation += [
            {"scope": "BTC price ranges", "condition": "Realized 30-day volatility rises above 1.5× the blended estimate "
             f"({btc_fc['sigma_annualized_blended'] * 150:.0f}% annualized): all bands are too narrow until the next weekly batch."},
            {"scope": "BTC base scenario", "condition": f"A 90-day close outside ${btc_fc['scenarios'][1]['low']:,.0f}–${btc_fc['scenarios'][1]['high']:,.0f}."},
            {"scope": "Regime read", "condition": "Credit and funding velocity and Emily's active panic both reach 60: treat bearish and severe bands as the working path."},
        ]
    for f in review["findings"]:
        if f["category"] == "failure_conditions":
            invalidation += [{"scope": "All forecasts (Challenger)", "condition": c} for c in f["evidence"]]
    invalidation.append({"scope": "Resolution", "condition": "If the Coin Metrics reference series is revised, resolution waits and records the revision. No forecast is deleted or rewritten."})

    # ---------------- executive assessment (facts, interpretation, missing evidence)
    facts = []
    if btc and tech.get("available"):
        facts.append({"id": "F1", "kind": "fact", "cites": ["coinmetrics:btc_close"],
                      "text": f"BTC closed at ${btc[-1][1]:,.0f} on {iso(btc[-1][0])} (Coin Metrics), {abs(tech['drawdown_from_ath_pct']):.0f}% below its all-time closing high."})
    elif crypto.get("btc_price_usd"):
        facts.append({"id": "F1", "kind": "fact", "cites": ["emily:btc_price"],
                      "text": f"BTC traded near ${crypto['btc_price_usd']:,.0f} at Emily's last snapshot ({emily.get('source_updated_at')})."})
    facts.append({"id": "F2", "kind": "fact", "cites": ["emily:vulnerability", "emily:active"],
                  "text": f"Emily's panic vulnerability is {scores.get('vulnerability')}/100 ({scores.get('vulnerability_band')}) and active panic {scores.get('active')}/100 ({scores.get('active_band')}); decision {emily.get('decision')}."})
    if fgi.get("value") is not None:
        facts.append({"id": "F3", "kind": "fact", "cites": ["emily:sentiment"], "text": f"Fear & Greed reads {fgi['value']} ({fgi.get('classification')})."})
    hy_l = (lst.get("hy_oas") or {})
    if hy_l.get("latest") is not None:
        ch = f" ({hy_l['change']:+.0f} bp over 20 observations)" if hy_l.get("change") is not None else ""
        facts.append({"id": "F4", "kind": "fact", "cites": ["fred:BAMLH0A0HYM2"], "text": f"US high-yield OAS is {hy_l['latest']:.2f}%{ch} as of {hy_l.get('date')}."})
    elif (macro.get("hy") or {}).get("value") is not None:
        facts.append({"id": "F4", "kind": "fact", "cites": ["fred:BAMLH0A0HYM2"],
                      "text": f"US high-yield OAS was {macro['hy']['value']:.2f}% on {macro['hy']['date']} (Emily's FRED pull)."})
    if stable.get("supply_usd"):
        facts.append({"id": "F5", "kind": "fact", "cites": ["emily:stablecoins"],
                      "text": f"USD stablecoin supply is ${stable['supply_usd'] / 1e9:,.1f}B ({stable.get('change_7d_pct', 0):+.2f}% over 7 days)."})
    interp = [
        {"id": "I1", "kind": "interpretation", "cites": thesis_cites[:], "text": f"Bitcoin regime: {btc_regime['label']}. Equities: {regimes['markets']['equities']['label']}. Credit: {regimes['markets']['credit']['label']}."},
        {"id": "I2", "kind": "interpretation", "cites": ["emily:vulnerability", "emily:active"] + (["fred:BAMLH0A0HYM2"] if hy_l.get("latest") is not None else []),
         "text": f"{liq['vulnerability_vs_active']['state']}. {regimes['system_state']}."},
    ]
    statement_checks = evidence.check_statements(facts + interp, index)
    missing_ev = [{"id": r["id"], "label": r["label"], "status": r["freshness"], "note": r.get("note")}
                  for r in report["records"] if r["freshness"] in ("missing", "stale") and r["kind"] != "hypothesis"]
    contrary_block = next((f for f in review["findings"] if f["category"] == "contradictory_evidence"), None)
    headline = (f"{regimes['system_state']}." if not blocked else
                "Controller withheld new forecasts: the reference price did not verify.")
    executive = {
        "headline": headline,
        "confidence_grade": grade,
        "data_quality": report["data_quality"],
        "facts": facts,
        "interpretation": interp,
        "contrary_evidence": contrary_block["evidence"] if contrary_block else [],
        "scenario_summary": ([f"{s['label']}: ${s['low']:,.0f}–${s['high']:,.0f} by {btc_fc['scenarios'][0]['horizon_days']} days ({s['model_mass']:.0%} model mass)"
                              if s["low"] else f"{s['label']}: below ${s['high']:,.0f} ({s['model_mass']:.0%} model mass)" for s in scenarios]),
        "missing_evidence": missing_ev,
        "statement_checks": statement_checks,
        "decision_note": "Educational research. No position, sizing or trade is implied.",
    }

    # ---------------- ledger: resolve, then issue the weekly batch (publish mode only)
    records = ledger.load(ledger_path)
    old_text = ledger_path.read_text(encoding="utf-8") if ledger_path.exists() else ""
    state = ledger.fold(records)
    price_sets = {"BTC": btc, "PENGU": pengu}
    resolutions = ledger.resolve_open(state, price_sets)
    batch_drafts: list[dict[str, Any]] = []
    regime_labels = {m: v["label"] for m, v in regimes["markets"].items()}
    input_hash = sha256_hex(canonical_json({"emily_updated": e_at, "btc_last": iso(btc[-1][0]) if btc else None,
                                            "pengu_last": iso(pengu[-1][0]) if pengu else None,
                                            "manifest": {k: v.get("retrieved_at") for k, v in sorted(manifest.items())}}))
    for sym in ("BTC", "PENGU"):
        f = fc.get(sym) or {}
        if not f.get("available"):
            continue
        ref_id = "coinmetrics:btc_close" if sym == "BTC" else "coingecko:pengu_daily"
        rc = evidence.reference_check(report, ref_id, require_peer=(sym == "BTC"))
        if blocked or not rc["ok"]:
            continue
        batch_id = f"FI-{iso_week_id(now)}-{sym}"
        as_of = parse_day(f["as_of"])
        common = {"batch_id": batch_id, "issued_at": iso(now), "asset": sym, "model_version": MODEL_VERSION,
                  "input_hash": input_hash, "regime_label": regime_labels["btc"], "regime_at_issue": regime_labels,
                  "reference": {"price": f["spot"], "as_of": f["as_of"], "source": f["price_source"], "evidence_id": ref_id},
                  "challenger_review": {"review_id": review["review_id"], "verdict": review["verdict"],
                                        "dispositions": dispositions},
                  "confidence_grade": grade, "supporting_evidence": thesis_cites[:], "assumptions": [a["text"] for a in ASSUMPTIONS],
                  "price_source": f["price_source"]}
        for e in f["events"]:
            batch_drafts.append({**common, "forecast_id": f"{batch_id}-{e['direction']}-{round(e['level_ratio'] * 100)}-{e['horizon_days']}d",
                                 "forecast_type": "binary_event", "probability": round(e["probability"], 4),
                                 "probability_kind": e["probability_kind"], "components": {"FI-LN-1": e["p_ln"], "FI-FHS-1": e["p_fhs"]},
                                 "reference_probability": e.get("reference_probability"),
                                 "challenger_analog": e.get("challenger_analog"),
                                 "event": {"kind": "daily_close_at_or_below" if e["direction"] == "below" else "daily_close_at_or_above",
                                           "level": round_sig(e["level"], 6), "level_ratio": e["level_ratio"], "horizon_days": e["horizon_days"],
                                           "window_start": iso(as_of + timedelta(days=1)), "window_end": iso(as_of + timedelta(days=e["horizon_days"])),
                                           "price_source": f["price_source"], "definition": e["definition"]},
                                 "invalidation": [i["condition"] for i in invalidation if i["scope"].startswith(("All", "Resolution"))]})
        for h, r in f["ranges"].items():
            batch_drafts.append({**common, "forecast_id": f"{batch_id}-range-{h}d", "forecast_type": "price_range",
                                 "price_range": {"horizon_days": int(h), "horizon_end": iso(as_of + timedelta(days=int(h))),
                                                 "quantiles": {k: round_sig(v, 6) for k, v in r["ensemble"].items()}},
                                 "probability_kind": "model quantiles (uncalibrated)",
                                 "invalidation": [i["condition"] for i in invalidation if i["scope"].startswith(("All", "Resolution"))]})
        for tm in f["timing"]:
            if tm["median_days"] is None:
                continue
            batch_drafts.append({**common, "forecast_id": f"{batch_id}-timing-{tm['direction']}-{round(tm['level_ratio'] * 100)}",
                                 "forecast_type": "timing", "timing": {"median_days": tm["median_days"], "window_days": tm["window_days"],
                                                                       "conditional_on_occurrence": True},
                                 "event": {"kind": "daily_close_at_or_below" if tm["direction"] == "below" else "daily_close_at_or_above",
                                           "level": round_sig(tm["level"], 6), "horizon_days": 90,
                                           "window_start": iso(as_of + timedelta(days=1)), "window_end": iso(as_of + timedelta(days=90)),
                                           "price_source": f["price_source"]},
                                 "linked_binary": f"{batch_id}-{tm['direction']}-{round(tm['level_ratio'] * 100)}-90d",
                                 "probability_kind": "timing conditional on occurrence"})
    issued_batches = sorted({d["batch_id"] for d in batch_drafts})
    already = [b for b in issued_batches if ledger.batch_exists(records, b)]
    written = {"issued": 0, "resolved": 0}
    if publish:
        for payload in resolutions:
            ledger.append(ledger_path, "resolution", payload, now)
            written["resolved"] += 1
        for d in batch_drafts:
            if d["batch_id"] in already:
                continue
            ledger.append(ledger_path, "issue", d, now)
            written["issued"] += 1
        new_text = ledger_path.read_text(encoding="utf-8") if ledger_path.exists() else ""
        if not ledger.verify_append_only(old_text, new_text):
            raise ledger.LedgerIntegrityError("ledger file was not append-only during this run")
        records = ledger.load(ledger_path)
        state = ledger.fold(records)

    # ---------------- scoring and learning
    scored = ledger.scored_records(state)
    batches = {r["batch_id"] for r in scored}
    pairs = [(r["probability"], r["outcome"]) for r in scored]
    refs = [r["reference_probability"] for r in scored] if all(r.get("reference_probability") is not None for r in scored) else None
    ranges_res = [s["resolution"] for s in state.values() if s["forecast"]["forecast_type"] == "price_range" and s["resolution"]
                  and s["resolution"].get("abs_log_error_median") is not None]
    timing_res = [s["resolution"] for s in state.values() if s["forecast"]["forecast_type"] == "timing" and s["resolution"]
                  and s["resolution"].get("outcome") in (0, 1)]
    live = {
        "issued": sum(1 for _ in state), "open": sum(1 for s in state.values() if not s["resolution"]),
        "resolved_binary": len(scored), "superseded": sum(1 for s in state.values() if s["superseded_by"]),
        "overall": scoring.summarize_binary(pairs, refs),
        "by_asset": scoring.group_scores(scored, "asset"),
        "by_regime": scoring.group_scores(scored, "regime"),
        "by_horizon": scoring.group_scores(scored, "horizon_days"),
        "calibration": scoring.calibration_bins(pairs),
        "calibration_status": scoring.calibration_status(len(scored), len(batches), scoring.nonoverlapping_batches(scored)),
        "price_range": {"n": len(ranges_res),
                        "median_abs_log_error": sorted(r["abs_log_error_median"] for r in ranges_res)[len(ranges_res) // 2] if ranges_res else None,
                        "inside_50": sum(1 for r in ranges_res if r.get("inside_50")) / len(ranges_res) if ranges_res else None,
                        "inside_90": sum(1 for r in ranges_res if r.get("inside_90")) / len(ranges_res) if ranges_res else None},
        "timing": {"n_resolved": len(timing_res), "observed": sum(1 for r in timing_res if r.get("status") == "observed"),
                   "censored": sum(1 for r in timing_res if r.get("status") == "censored"),
                   "mean_abs_error_days": (sum(r["abs_error_days"] for r in timing_res if r.get("abs_error_days") is not None) /
                                           max(1, sum(1 for r in timing_res if r.get("abs_error_days") is not None))) if timing_res else None},
    }
    bt = scoring.backtest_summary(forecast.walk_forward(btc)) if (btc and not skip_backtest) else {"available": False, "reason": "BTC daily history not fetched yet" if not btc else "skipped"}

    recent = []
    for fid, s in sorted(state.items(), key=lambda kv: kv[1]["issued_seq"], reverse=True)[:60]:
        f, r = s["forecast"], s["resolution"]
        recent.append({"forecast_id": fid, "type": f["forecast_type"], "asset": f["asset"], "issued_at": f["issued_at"],
                       "probability": f.get("probability"), "event": f.get("event"), "price_range": f.get("price_range"),
                       "timing": f.get("timing"), "regime": f.get("regime_label"), "model_version": f["model_version"],
                       "resolution": r, "superseded_by": s["superseded_by"], "revision_chain": ledger.revision_chain(state, fid)})

    def engine(ok: bool, waiting: str) -> str:
        return "functional" if ok else waiting

    status = {
        "evidence_verification": "functional",
        "regime_detection": "functional" if any(r["coverage"] >= 0.5 for m in regimes["markets"].values() for r in m["regimes"]) else "insufficient evidence",
        "liquidity_credit": "functional (some indicators unavailable by design)",
        "price_engine": engine(btc_fc.get("available", False), "waiting for BTC history"),
        "timing_engine": engine(btc_fc.get("available", False), "waiting for BTC history"),
        "cycle_analysis": engine(cycles.get("available", False), "waiting for BTC history"),
        "challenger": "functional",
        "crypto_stress": engine(bool(crypto_out["assets"].get("PENGU", {}).get("stress_matrix")), "waiting for PENGU and BTC history"),
        "forecast_ledger": "functional" if publish else "functional (preview: nothing written)",
        "learning_backtest": engine(bt.get("available", False), "skipped in this run" if (skip_backtest and btc) else "waiting for BTC history"),
    }

    trimmed_records = [{k: r.get(k) for k in ("id", "label", "metric", "value", "unit", "kind", "tier", "source_label", "source_url",
                                              "observed_at", "freshness", "age_hours", "corroboration", "classification", "family",
                                              "flags", "note", "derived_from")} for r in report["records"]]
    output = {
        "license": "CC-BY-4.0",
        "schema_version": 1,
        "model_version": MODEL_VERSION,
        "generated_at": iso(now),
        "mode": "published" if publish else "preview",
        "mode_note": ("Forecasts below are recorded in the permanent ledger." if publish else
                      "Preview build: forecasts are computed and shown but NOT written to the permanent ledger. "
                      "Recording starts on main after the owner approves the merge."),
        "status": status,
        "executive": executive,
        "emily": {"updated_at": e_at, "decision": emily.get("decision"), "headline": emily.get("headline"), "scores": scores,
                  "quality": emily.get("quality")},
        "regimes": regimes,
        "liquidity": {k: liq[k] for k in ("indicators", "scores", "vulnerability_vs_active", "threshold_note")},
        "cycle": cycles, "technicals": tech, "volume": vol_div, "correlations": correlations, "crises": crises,
        "forecasts": fc,
        "scenarios": scenarios,
        "crypto": crypto_out,
        "challenger": {**review, "dispositions": dispositions, "blocked_issuance": blocked},
        "invalidation": invalidation,
        "ledger": {"live": live, "recent": recent, "batches_this_run": issued_batches, "batches_already_recorded": already,
                   "pending_batch_preview": batch_drafts[:12] if not publish else [], "pending_batch_size": len(batch_drafts),
                   "resolutions_pending": len(resolutions), "written": written,
                   "head_hash": records[-1]["hash"] if records else None, "entries": len(records),
                   "legacy": legacy_ledger(research_dir / "forecast-ledger.csv", now),
                   "policy": ("One batch per asset per ISO week, issued whatever the conditions, so the record cannot be curated. "
                              "Revisions create new IDs; originals stay scored.")},
        "backtest": bt,
        "evidence": {**{k: report[k] for k in ("generated_at", "data_quality", "required_usable_share", "counts", "conflicts",
                                                "missing", "stale", "correlated", "families")},
                     "records": trimmed_records, "corroboration": report["corroboration"]},
        "institutions": institutions,
        "emily_hypotheses": research_ledger.get("hypotheses", []),
        "assumptions": ASSUMPTIONS,
        "rules": NON_NEGOTIABLES,
        "manifest": manifest,
    }
    # Independent research view, assembled after forecast scoring and ledger writes.
    output["systemic_monitor"] = systemic_snapshot(
        fred.get("SP500", []), manifest,
        _load_json(research_dir / "forecast-intelligence" / "systemic-monitor.json", {}))
    return output


def _clean(obj: Any) -> Any:
    """JSON-safe: NaN/inf become null so the page never shows a fabricated number."""
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, dict):
        return {str(k): _clean(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_clean(v) for v in obj]
    if isinstance(obj, (date, datetime)):
        return iso(obj)
    return obj


def write_outputs(output: dict[str, Any], out_path: Path = OUTPUT_PATH, ledger_path: Path = LEDGER_PATH,
                  public_ledger_path: Path = PUBLIC_LEDGER_PATH) -> None:
    out_path.write_text(json.dumps(_clean(output), separators=(",", ":"), ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
    records = ledger.load(ledger_path)
    public_ledger_path.write_text(json.dumps({"license": "CC-BY-4.0", "generated_at": output["generated_at"],
                                              "entries": len(records),
                                              "head_hash": records[-1]["hash"] if records else None, "records": records},
                                             indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Build Paramaribo Letter Forecast Intelligence")
    parser.add_argument("--offline", action="store_true", help="use cached data only")
    parser.add_argument("--publish", action="store_true", help="write issued forecasts and resolutions to the permanent ledger")
    parser.add_argument("--now", help="override the clock (ISO timestamp), for reproducible runs")
    parser.add_argument("--skip-backtest", action="store_true")
    args = parser.parse_args(argv)
    if args.publish and os.environ.get("GITHUB_REF") not in (None, "refs/heads/main"):
        raise SystemExit("--publish is only allowed on main")
    now = parse_time(args.now) if args.now else None
    output = run(now=now, offline=args.offline, publish=args.publish, skip_backtest=args.skip_backtest)
    write_outputs(output)
    st = output["status"]
    print(f"Forecast Intelligence {output['mode']} {output['generated_at']} data={output['executive']['data_quality']} "
          f"confidence={output['executive']['confidence_grade']} price_engine={st['price_engine']} "
          f"ledger_entries={output['ledger']['entries']} written={output['ledger']['written']}")
