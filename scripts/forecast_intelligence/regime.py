"""B. Market Regime Detection Engine.

BTC, equities and credit are assessed independently. Each of the eight regimes is a list of
weighted, observable conditions. A regime's score is the share of its observed condition weight
that is satisfied; coverage is the share of its condition weight that could be observed at all.
Mixed and uncertain states are first-class outputs, and nothing assumes the regimes occur in order.
"""

from __future__ import annotations

from typing import Any, Callable

REGIMES = [
    "speculative_expansion", "valuation_deterioration", "liquidity_contraction", "credit_deterioration",
    "forced_deleveraging", "capitulation", "accumulation", "recovery",
]
REGIME_LABELS = {
    "speculative_expansion": "Speculative expansion",
    "valuation_deterioration": "Valuation deterioration",
    "liquidity_contraction": "Liquidity contraction",
    "credit_deterioration": "Credit deterioration",
    "forced_deleveraging": "Forced deleveraging",
    "capitulation": "Capitulation",
    "accumulation": "Accumulation",
    "recovery": "Recovery",
}
STRESS_REGIMES = {"liquidity_contraction", "credit_deterioration", "forced_deleveraging", "capitulation"}
ACTIVE_CRISIS_REGIMES = {"forced_deleveraging", "capitulation"}

Cond = tuple[str, Callable[[dict[str, Any]], bool | None], float]


def _has(f: dict[str, Any], *keys: str) -> bool:
    return all(f.get(k) is not None for k in keys)


def c(text: str, keys: tuple[str, ...], test: Callable[[dict[str, Any]], bool], weight: float) -> Cond:
    return (text, lambda f: test(f) if _has(f, *keys) else None, weight)


BTC_RULES: dict[str, list[Cond]] = {
    "speculative_expansion": [
        c("Price above a rising 200-day average", ("price_vs_sma200_pct", "sma200_slope_20d_pct"),
          lambda f: f["price_vs_sma200_pct"] > 0 and f["sma200_slope_20d_pct"] > 0, 2),
        c("90-day momentum above +30%", ("momentum_90d_pct",), lambda f: f["momentum_90d_pct"] > 30, 2),
        c("Within 10% of the all-time high", ("drawdown_from_ath_pct",), lambda f: f["drawdown_from_ath_pct"] > -10, 1),
        c("Cross-venue funding above 0.03% per 8h", ("funding_pct",), lambda f: f["funding_pct"] > 0.03, 1),
        c("Fear & Greed at 75 or higher", ("fear_greed",), lambda f: f["fear_greed"] >= 75, 1),
        c("MVRV at 2.5 or higher", ("mvrv",), lambda f: f["mvrv"] >= 2.5, 1),
    ],
    "valuation_deterioration": [
        c("10–35% below the all-time high", ("drawdown_from_ath_pct",), lambda f: -35 <= f["drawdown_from_ath_pct"] <= -10, 2),
        c("30-day momentum negative while still above the 200-day average", ("momentum_30d_pct", "price_vs_sma200_pct"),
          lambda f: f["momentum_30d_pct"] < 0 and f["price_vs_sma200_pct"] > 0, 2),
        c("Price below the 50-day average", ("sma50_gap_pct",), lambda f: f["sma50_gap_pct"] < 0, 1),
        c("MVRV still at 1.8 or higher", ("mvrv",), lambda f: f["mvrv"] >= 1.8, 1),
    ],
    "liquidity_contraction": [
        c("Stablecoin supply shrinking over 7 days", ("stablecoin_7d_pct",), lambda f: f["stablecoin_7d_pct"] < 0, 2),
        c("Liquidity-tightness index at 60 or higher", ("liquidity_tightness",), lambda f: f["liquidity_tightness"] >= 60, 2),
        c("Spot ETF flows negative over the latest five recorded sessions", ("etf_5d_usd_m",), lambda f: f["etf_5d_usd_m"] < 0, 1),
        c("Broad dollar rising over five observations", ("dollar_5obs_pct",), lambda f: f["dollar_5obs_pct"] > 0.5, 1),
    ],
    "credit_deterioration": [
        c("Credit-level or credit-velocity index at 60 or higher", ("credit_worst",), lambda f: f["credit_worst"] >= 60, 2),
        c("HY spread up 25 bp or more over 20 observations", ("hy_change_bp",), lambda f: f["hy_change_bp"] >= 25, 1),
    ],
    "forced_deleveraging": [
        c("Emily's forced-deleveraging component at 60 or higher", ("emily_forced_deleveraging",),
          lambda f: f["emily_forced_deleveraging"] >= 60, 3),
        c("Open interest down 15% or more in 7 days while price fell", ("oi_change_7d_pct", "momentum_7d_pct"),
          lambda f: f["oi_change_7d_pct"] <= -15 and f["momentum_7d_pct"] < 0, 2),
        c("Funding at or below zero", ("funding_pct",), lambda f: f["funding_pct"] <= 0, 1),
        c("Price below the 50-day average", ("sma50_gap_pct",), lambda f: f["sma50_gap_pct"] < 0, 1),
    ],
    "capitulation": [
        c("50% or more below the all-time high", ("drawdown_from_ath_pct",), lambda f: f["drawdown_from_ath_pct"] <= -50, 2),
        c("Fear & Greed at 15 or lower", ("fear_greed",), lambda f: f["fear_greed"] <= 15, 2),
        c("MVRV at or below 1.0 (price at or below the realized-price proxy)", ("mvrv",), lambda f: f["mvrv"] <= 1.0, 2),
        c("RSI(14) at 30 or lower", ("rsi14",), lambda f: f["rsi14"] <= 30, 1),
        c("30-day volatility above 90-day volatility", ("vol30", "vol90"), lambda f: f["vol30"] > f["vol90"], 1),
        c("Emily's active-panic meter at 50 or higher", ("emily_active",), lambda f: f["emily_active"] >= 50, 1),
    ],
    "accumulation": [
        c("50% or more below the all-time high", ("drawdown_from_ath_pct",), lambda f: f["drawdown_from_ath_pct"] <= -50, 2),
        c("30-day volatility below 90-day volatility", ("vol30", "vol90"), lambda f: f["vol30"] < f["vol90"], 2),
        c("30-day momentum within ±10%", ("momentum_30d_pct",), lambda f: abs(f["momentum_30d_pct"]) < 10, 1),
        c("Funding near zero (|funding| < 0.005% per 8h)", ("funding_pct",), lambda f: abs(f["funding_pct"]) < 0.005, 1),
        c("Stablecoin supply growing over 7 days", ("stablecoin_7d_pct",), lambda f: f["stablecoin_7d_pct"] > 0, 1),
        c("MVRV at or below 1.2", ("mvrv",), lambda f: f["mvrv"] <= 1.2, 1),
    ],
    "recovery": [
        c("Reclaimed the 200-day average within the last 60 days", ("reclaimed_sma200",), lambda f: f["reclaimed_sma200"], 2),
        c("At least 30% above the 90-day low", ("rebound_from_90d_low_pct",), lambda f: f["rebound_from_90d_low_pct"] >= 30, 2),
        c("50-day average above the 200-day average", ("sma50_vs_sma200_pct",), lambda f: f["sma50_vs_sma200_pct"] > 0, 1),
        c("Credit-velocity index below 40", ("credit_velocity",), lambda f: f["credit_velocity"] < 40, 1),
        c("Stablecoin supply growing over 7 days", ("stablecoin_7d_pct",), lambda f: f["stablecoin_7d_pct"] > 0, 1),
    ],
}

EQUITY_RULES: dict[str, list[Cond]] = {
    "speculative_expansion": [
        c("S&P 500 above its 200-day average", ("sp_vs_sma200_pct",), lambda f: f["sp_vs_sma200_pct"] > 0, 2),
        c("S&P 500 within 5% of its 1-year high", ("sp_drawdown_pct",), lambda f: f["sp_drawdown_pct"] > -5, 1),
        c("VIX below 15", ("vix",), lambda f: f["vix"] < 15, 1),
        c("Equity–rates divergence (Emily) at 60 or higher", ("equity_rates",), lambda f: f["equity_rates"] >= 60, 1),
    ],
    "valuation_deterioration": [
        c("S&P 500 5–15% below its 1-year high", ("sp_drawdown_pct",), lambda f: -15 <= f["sp_drawdown_pct"] <= -5, 2),
        c("Nasdaq lagging the S&P 500 over five observations", ("nasdaq_vs_sp_pp",), lambda f: f["nasdaq_vs_sp_pp"] < 0, 1),
        c("10-year yield at 4.5% or higher", ("ust_10y",), lambda f: f["ust_10y"] >= 4.5, 1),
        c("Equity–rates divergence (Emily) at 50 or higher", ("equity_rates",), lambda f: f["equity_rates"] >= 50, 1),
    ],
    "liquidity_contraction": [
        c("Liquidity-tightness index at 60 or higher", ("liquidity_tightness",), lambda f: f["liquidity_tightness"] >= 60, 2),
        c("Broad dollar rising over five observations", ("dollar_5obs_pct",), lambda f: f["dollar_5obs_pct"] > 0.5, 1),
        c("10-year yield up 25 bp or more over 20 observations", ("ust_10y_change_bp",), lambda f: f["ust_10y_change_bp"] >= 25, 1),
    ],
    "credit_deterioration": [
        c("Credit-level or credit-velocity index at 60 or higher", ("credit_worst",), lambda f: f["credit_worst"] >= 60, 2),
        c("HY spread up 25 bp or more over 20 observations", ("hy_change_bp",), lambda f: f["hy_change_bp"] >= 25, 1),
    ],
    "forced_deleveraging": [
        c("VIX at 30 or higher", ("vix",), lambda f: f["vix"] >= 30, 2),
        c("S&P 500 down 5% or more over five observations", ("sp_5obs_pct",), lambda f: f["sp_5obs_pct"] <= -5, 2),
        c("VIX up 30% or more over five observations", ("vix_5obs_pct",), lambda f: f["vix_5obs_pct"] >= 30, 1),
    ],
    "capitulation": [
        c("S&P 500 20% or more below its 1-year high", ("sp_drawdown_pct",), lambda f: f["sp_drawdown_pct"] <= -20, 2),
        c("VIX at 35 or higher", ("vix",), lambda f: f["vix"] >= 35, 2),
        c("S&P 500 down 7% or more over five observations", ("sp_5obs_pct",), lambda f: f["sp_5obs_pct"] <= -7, 1),
    ],
    "accumulation": [
        c("S&P 500 15% or more below its 1-year high", ("sp_drawdown_pct",), lambda f: f["sp_drawdown_pct"] <= -15, 1),
        c("S&P 500 20-observation change within ±3%", ("sp_20obs_pct",), lambda f: abs(f["sp_20obs_pct"]) <= 3, 1),
        c("S&P 500 below its 200-day average", ("sp_vs_sma200_pct",), lambda f: f["sp_vs_sma200_pct"] < 0, 1),
        c("VIX between 20 and 30 and falling", ("vix", "vix_5obs_pct"), lambda f: 20 <= f["vix"] < 30 and f["vix_5obs_pct"] < 0, 1),
    ],
    "recovery": [
        c("S&P 500 reclaimed its 200-day average within 60 days", ("sp_reclaimed_sma200",), lambda f: f["sp_reclaimed_sma200"], 2),
        c("Drawdown back inside 10% after being 15% or deeper within 120 days", ("sp_drawdown_pct", "sp_worst_dd_120d_pct"),
          lambda f: f["sp_drawdown_pct"] > -10 and f["sp_worst_dd_120d_pct"] <= -15, 2),
        c("VIX below 20", ("vix",), lambda f: f["vix"] < 20, 1),
    ],
}

CREDIT_RULES: dict[str, list[Cond]] = {
    "speculative_expansion": [
        c("HY OAS at 3.0% or tighter", ("hy",), lambda f: f["hy"] <= 3.0, 2),
        c("HY OAS in the tightest 20% of the past year", ("hy_pct_1y",), lambda f: f["hy_pct_1y"] <= 20, 1),
        c("CCC − HY gap narrowing over 20 observations", ("ccc_hy_change_bp",), lambda f: f["ccc_hy_change_bp"] < 0, 1),
    ],
    "valuation_deterioration": [
        c("HY OAS still at 3.5% or tighter", ("hy",), lambda f: f["hy"] <= 3.5, 1),
        c("HY OAS widened 10 bp or more over 20 observations", ("hy_change_bp",), lambda f: f["hy_change_bp"] >= 10, 2),
    ],
    "liquidity_contraction": [
        c("Liquidity-tightness index at 60 or higher", ("liquidity_tightness",), lambda f: f["liquidity_tightness"] >= 60, 2),
        c("SOFR above IORB", ("sofr_iorb_bp",), lambda f: f["sofr_iorb_bp"] > 0, 1),
    ],
    "credit_deterioration": [
        c("HY OAS up 25 bp or more over 20 observations", ("hy_change_bp",), lambda f: f["hy_change_bp"] >= 25, 2),
        c("HY OAS in the widest 30% of the past year", ("hy_pct_1y",), lambda f: f["hy_pct_1y"] >= 70, 1),
        c("CCC OAS up 50 bp or more over 20 observations", ("ccc_change_bp",), lambda f: f["ccc_change_bp"] >= 50, 2),
        c("CCC − HY gap widening over 20 observations", ("ccc_hy_change_bp",), lambda f: f["ccc_hy_change_bp"] > 0, 1),
    ],
    "forced_deleveraging": [
        c("HY OAS up 75 bp or more over 20 observations", ("hy_change_bp",), lambda f: f["hy_change_bp"] >= 75, 2),
        c("VIX at 30 or higher", ("vix",), lambda f: f["vix"] >= 30, 1),
        c("SOFR at least 10 bp above IORB", ("sofr_iorb_bp",), lambda f: f["sofr_iorb_bp"] >= 10, 1),
    ],
    "capitulation": [
        c("HY OAS at 6% or wider", ("hy",), lambda f: f["hy"] >= 6.0, 2),
        c("HY OAS in the widest 5% of the past year", ("hy_pct_1y",), lambda f: f["hy_pct_1y"] >= 95, 1),
        c("CCC OAS at 12% or wider", ("ccc",), lambda f: f["ccc"] >= 12.0, 1),
    ],
    "accumulation": [
        c("HY OAS at 5% or wider but no longer widening", ("hy", "hy_change_bp"), lambda f: f["hy"] >= 5.0 and f["hy_change_bp"] <= 0, 2),
    ],
    "recovery": [
        c("HY OAS tightened 25 bp or more over 20 observations", ("hy_change_bp",), lambda f: f["hy_change_bp"] <= -25, 2),
        c("CCC OAS tightening", ("ccc_change_bp",), lambda f: f["ccc_change_bp"] < 0, 1),
    ],
}

RULES = {"btc": BTC_RULES, "equities": EQUITY_RULES, "credit": CREDIT_RULES}
MARKET_LABELS = {"btc": "Bitcoin", "equities": "US equities", "credit": "US credit"}


def evaluate(rules: dict[str, list[Cond]], features: dict[str, Any]) -> list[dict[str, Any]]:
    results = []
    for regime in REGIMES:
        conds = rules.get(regime, [])
        total = sum(w for _, _, w in conds)
        met, observed, rows = 0.0, 0.0, []
        for text, test, weight in conds:
            outcome = test(features)
            if outcome is not None:
                observed += weight
                met += weight if outcome else 0.0
            rows.append({"condition": text, "weight": weight,
                         "status": "missing" if outcome is None else ("met" if outcome else "not met")})
        coverage = observed / total if total else 0.0
        results.append({
            "regime": regime, "label": REGIME_LABELS[regime],
            "score": round(met / observed, 3) if observed else None,
            "coverage": round(coverage, 3),
            "conditions": rows,
        })
    return results


def classify(results: list[dict[str, Any]], min_coverage: float = 0.5, min_score: float = 0.5,
             mixed_margin: float = 0.1) -> dict[str, Any]:
    eligible = sorted((r for r in results if r["score"] is not None and r["coverage"] >= min_coverage),
                      key=lambda r: (-r["score"], -r["coverage"], REGIMES.index(r["regime"])))
    if not eligible:
        return {"state": "uncertain", "label": "Uncertain: too little evidence", "primary": None, "secondary": None}
    top = eligible[0]
    if top["score"] < min_score:
        return {"state": "uncertain", "label": f"Uncertain: no regime has a majority of its evidence (best: {top['label']} {top['score']:.0%})",
                "primary": top["regime"], "secondary": None}
    rivals = [r for r in eligible[1:] if r["score"] >= min_score and top["score"] - r["score"] <= mixed_margin]
    if rivals:
        names = " / ".join([top["label"]] + [r["label"] for r in rivals])
        return {"state": "mixed", "label": f"Mixed: {names}", "primary": top["regime"],
                "secondary": [r["regime"] for r in rivals]}
    return {"state": "clear", "label": top["label"], "primary": top["regime"], "secondary": None}


def detect(features_by_market: dict[str, dict[str, Any]], emily_scores: dict[str, Any] | None = None) -> dict[str, Any]:
    markets = {}
    for market, features in features_by_market.items():
        results = evaluate(RULES[market], features)
        verdict = classify(results)
        primary = verdict.get("primary")
        stress_flag = primary in STRESS_REGIMES and verdict["state"] != "uncertain"
        markets[market] = {
            "market": market, "label": MARKET_LABELS[market], **verdict,
            "regimes": results,
            "in_stress_regime": stress_flag,
            "in_active_crisis_regime": (primary in ACTIVE_CRISIS_REGIMES or
                                        any(s in ACTIVE_CRISIS_REGIMES for s in (verdict.get("secondary") or [])))
                                       and verdict["state"] != "uncertain",
            "features": {k: v for k, v in features.items() if not isinstance(v, (list, dict))},
        }
    emily_scores = emily_scores or {}
    active_markets = [m for m, v in markets.items() if v["in_active_crisis_regime"]]
    stress_markets = [m for m, v in markets.items() if v["in_stress_regime"]]
    emily_active = emily_scores.get("active")
    if len(active_markets) >= 2 and (emily_active or 0) >= 60:
        system = "Active crisis: forced selling is synchronized across markets"
    elif active_markets:
        system = f"Contained active stress in {', '.join(MARKET_LABELS[m] for m in active_markets)}; not synchronized across markets"
    elif stress_markets:
        system = f"Vulnerability: stress regimes in {', '.join(MARKET_LABELS[m] for m in stress_markets)}, no forced selling detected"
    else:
        system = "No stress regime dominates the available evidence"
    return {
        "markets": markets,
        "system_state": system,
        "active_crisis_rule": "An active crisis requires forced deleveraging or capitulation in at least two markets and Emily's active-panic meter at 60 or higher.",
        "method": ("Score = satisfied condition weight ÷ observed condition weight. Coverage = observed ÷ total weight. "
                   "Regimes below 50% coverage are not ranked. A top score under 50% is reported as uncertain; "
                   "rivals within 10 points are reported as mixed."),
    }
