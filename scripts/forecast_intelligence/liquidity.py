"""C. Global Liquidity and Credit Engine.

Each indicator documents its source, unit, cadence and publication lag. Indicators with no free
source are listed as unavailable rather than approximated. Scores are 0-100 indices that rank
conditions; they are not probabilities of a crisis.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any, Sequence

from .common import Observation, iso, mean, percentile_rank

THRESHOLD_NOTE = ("Score thresholds are v1 judgment settings, fixed before any outcome was scored. "
                  "They are not calibrated and change only with a model-version bump.")

INDICATORS: list[dict[str, Any]] = [
    {"id": "global_m2", "label": "Global M2", "family": "money", "unavailable":
        "No free, FX-consistent global M2 aggregate exists. US M2 is shown as a partial proxy only."},
    {"id": "us_m2", "label": "US M2 money stock", "fred": "M2SL", "unit": "USD bn", "cadence": "monthly",
     "family": "money", "window": 3, "change": "pct", "lag": "about four weeks after month-end"},
    {"id": "fed_balance_sheet", "label": "Fed total assets (H.4.1)", "fred": "WALCL", "unit": "USD bn", "scale": 0.001,
     "cadence": "weekly", "family": "fed_liquidity", "window": 13, "change": "pct", "lag": "published Thursday for Wednesday"},
    {"id": "tga", "label": "Treasury General Account", "fred": "WTREGEN", "unit": "USD bn", "scale": 0.001,
     "cadence": "weekly", "family": "fed_liquidity", "window": 13, "change": "pct", "lag": "weekly average, published Thursday"},
    {"id": "on_rrp", "label": "Overnight reverse repo", "fred": "RRPONTSYD", "unit": "USD bn", "cadence": "daily_trading",
     "family": "fed_liquidity", "window": 20, "change": "abs", "lag": "same day"},
    {"id": "sofr", "label": "SOFR", "fred": "SOFR", "unit": "%", "cadence": "daily_trading", "family": "funding",
     "window": 20, "change": "bp", "lag": "next business day"},
    {"id": "iorb", "label": "Interest on reserve balances", "fred": "IORB", "unit": "%", "cadence": "daily_trading",
     "family": "funding", "window": 20, "change": "bp", "lag": "policy rate"},
    {"id": "ust_2y", "label": "US 2-year Treasury", "fred": "DGS2", "unit": "%", "cadence": "daily_trading",
     "family": "rates", "window": 20, "change": "bp", "lag": "next business day"},
    {"id": "ust_10y", "label": "US 10-year Treasury", "fred": "DGS10", "unit": "%", "cadence": "daily_trading",
     "family": "rates", "window": 20, "change": "bp", "lag": "next business day"},
    {"id": "ust_30y", "label": "US 30-year Treasury", "fred": "DGS30", "unit": "%", "cadence": "daily_trading",
     "family": "rates", "window": 20, "change": "bp", "lag": "next business day"},
    {"id": "jgb_10y", "label": "Japan 10-year government bond (OECD)", "fred": "IRLTLT01JPM156N", "unit": "%",
     "cadence": "monthly_lagged", "family": "japan", "window": 3, "change": "bp",
     "lag": "monthly average, published with a lag of one to two months"},
    {"id": "usd_jpy", "label": "USD/JPY (H.10)", "fred": "DEXJPUS", "unit": "JPY per USD", "cadence": "daily_lagged",
     "family": "japan", "window": 20, "change": "pct", "lag": "H.10 is released weekly"},
    {"id": "hy_oas", "label": "US high-yield OAS", "fred": "BAMLH0A0HYM2", "unit": "%", "cadence": "daily_trading",
     "family": "credit_spreads", "window": 20, "change": "bp", "lag": "next business day"},
    {"id": "ccc_oas", "label": "US CCC & lower OAS", "fred": "BAMLH0A3HYC", "unit": "%", "cadence": "daily_trading",
     "family": "credit_spreads", "window": 20, "change": "bp", "lag": "next business day"},
    {"id": "bank_cds", "label": "Bank CDS", "family": "bank_credit", "unavailable":
        "Single-name and index bank CDS are paid vendor data; no free source is configured."},
    {"id": "private_credit", "label": "Private credit deterioration", "family": "private_credit", "unavailable":
        "No free, timely private-credit default or non-accrual series. BDC filings are quarterly and manual."},
    {"id": "move", "label": "MOVE (Treasury implied volatility)", "family": "volatility", "unavailable":
        "The ICE BofA MOVE index is proprietary; no free feed is configured."},
    {"id": "vix", "label": "VIX", "fred": "VIXCLS", "unit": "index", "cadence": "daily_trading", "family": "volatility",
     "window": 20, "change": "abs", "lag": "next business day"},
]


def _series(fred: dict[str, list[tuple[date, float]]], spec: dict[str, Any]) -> list[tuple[date, float]]:
    rows = fred.get(spec.get("fred", ""), []) or []
    scale = spec.get("scale", 1.0)
    return [(d, v * scale) for d, v in rows]


def series_stats(rows: Sequence[tuple[date, float]], window: int, change: str) -> dict[str, Any]:
    if not rows:
        return {"latest": None}
    latest_day, latest = rows[-1]
    out: dict[str, Any] = {"latest": latest, "date": iso(latest_day), "observations": len(rows)}
    if len(rows) > window:
        prior = rows[-1 - window][1]
        if change == "pct" and prior:
            out["change"] = (latest / prior - 1.0) * 100
            out["change_unit"] = "%"
        elif change == "bp":
            out["change"] = (latest - prior) * 100
            out["change_unit"] = "bp"
        else:
            out["change"] = latest - prior
            out["change_unit"] = "same unit as level"
        out["change_window_obs"] = window
    cutoff = latest_day - timedelta(days=365)
    year = [v for d, v in rows if d >= cutoff]
    if len(year) >= 40:
        out["percentile_1y"] = percentile_rank(year, latest)
        out["range_1y"] = [min(year), max(year)]
    return out


def _on_or_before(rows: Sequence[tuple[date, float]], day: date) -> float | None:
    value = None
    for d, v in rows:
        if d <= day:
            value = v
        else:
            break
    return value


def net_liquidity(walcl: Sequence[tuple[date, float]], tga: Sequence[tuple[date, float]],
                  rrp: Sequence[tuple[date, float]]) -> list[tuple[date, float]]:
    """Fed assets − TGA − ON RRP (USD bn), on Fed balance-sheet dates."""
    out = []
    for d, assets in walcl:
        t = _on_or_before(tga, d)
        r = _on_or_before(rrp, d)
        if t is None or r is None:
            continue
        out.append((d, assets - t - r))
    return out


def spread(a: Sequence[tuple[date, float]], b: Sequence[tuple[date, float]], factor: float = 100.0) -> list[tuple[date, float]]:
    bd = dict(b)
    return [(d, (v - bd[d]) * factor) for d, v in a if d in bd]


def clamp01(x: float) -> float:
    return max(0.0, min(1.0, x))


def composite(name: str, components: list[tuple[str, float | None, float, str]], min_coverage: float = 0.5) -> dict[str, Any]:
    """components: (label, risk 0..1 or None, weight, evidence text)."""
    total = sum(w for _, _, w, _ in components)
    usable = [(n, r, w, e) for n, r, w, e in components if r is not None]
    covered = sum(w for _, _, w, _ in usable)
    coverage = covered / total if total else 0.0
    detail = [{"name": n, "risk": round(r * 100) if r is not None else None, "weight": w, "evidence": e,
               "status": "observed" if r is not None else "missing"} for n, r, w, e in components]
    score = round(sum(r * w for _, r, w, _ in usable) / covered * 100) if covered and coverage >= min_coverage else None
    return {"name": name, "score": score, "coverage": round(coverage, 3), "components": detail,
            "kind": "index_not_probability",
            "withheld_reason": None if score is not None else f"coverage {coverage:.0%} is below {min_coverage:.0%}"}


def farside_flows(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    if not rows:
        return {"latest": None}
    rows = sorted(rows, key=lambda r: r["date"])
    last5 = rows[-5:]
    return {"latest": rows[-1]["total_usd_m"], "date": rows[-1]["date"],
            "sum_5_sessions_usd_m": sum(r["total_usd_m"] for r in last5), "sessions": len(last5),
            "observations": len(rows)}


def analyze(fred: dict[str, list[tuple[date, float]]], emily: dict[str, Any] | None,
            farside: Sequence[dict[str, Any]], depth: dict[str, Any] | None,
            manifest: dict[str, Any], now: datetime) -> dict[str, Any]:
    emily = emily or {}
    indicators: list[dict[str, Any]] = []
    observations: list[Observation] = []
    stats: dict[str, dict[str, Any]] = {}
    series: dict[str, list[tuple[date, float]]] = {}

    for spec in INDICATORS:
        row = {"id": spec["id"], "label": spec["label"], "family": spec["family"]}
        if "unavailable" in spec:
            row.update({"status": "unavailable", "reason": spec["unavailable"]})
            observations.append(Observation(id=f"unavailable:{spec['id']}", metric=spec["id"], label=spec["label"], value=None,
                                            unit="", source_id="fi_engine", observed_at=None, cadence="static",
                                            family=spec["family"], note=spec["unavailable"]))
            indicators.append(row)
            continue
        rows = _series(fred, spec)
        series[spec["id"]] = rows
        st = series_stats(rows, spec["window"], spec["change"])
        stats[spec["id"]] = st
        info = manifest.get(f"fred:{spec['fred']}", {})
        row.update({"source": "FRED", "series": spec["fred"], "unit": spec["unit"], "cadence": spec["cadence"],
                    "lag": spec["lag"], "url": f"https://fred.stlouisfed.org/series/{spec['fred']}", **st,
                    "retrieved_at": info.get("retrieved_at"), "fetch_error": info.get("error")})
        row["status"] = "observed" if st.get("latest") is not None else ("fetch_failed" if info.get("error") else "not_fetched")
        indicators.append(row)
        observations.append(Observation(
            id=f"fred:{spec['fred']}", metric=spec["id"], label=spec["label"], value=st.get("latest"), unit=spec["unit"],
            source_id="fred", observed_at=st.get("date"), retrieved_at=info.get("retrieved_at"), cadence=spec["cadence"],
            family=spec["family"], url=row["url"], note=info.get("error")))

    # Derived liquidity and funding measures.
    nl = net_liquidity(series.get("fed_balance_sheet", []), series.get("tga", []), series.get("on_rrp", []))
    series["net_liquidity"] = nl
    sofr_iorb = spread(series.get("sofr", []), series.get("iorb", []))
    curve = spread(series.get("ust_10y", []), series.get("ust_2y", []))
    ccc_hy = spread(series.get("ccc_oas", []), series.get("hy_oas", []))
    derived_specs = [
        ("net_liquidity", "Net liquidity (Fed assets − TGA − ON RRP)", nl, "USD bn", 13, "pct", "weekly",
         ["fred:WALCL", "fred:WTREGEN", "fred:RRPONTSYD"], "fed_liquidity"),
        ("sofr_iorb", "SOFR − IORB", sofr_iorb, "bp", 5, "abs", "daily_trading", ["fred:SOFR", "fred:IORB"], "funding"),
        ("curve_2s10s", "10y − 2y Treasury curve", curve, "bp", 20, "abs", "daily_trading", ["fred:DGS10", "fred:DGS2"], "rates"),
        ("ccc_minus_hy", "CCC OAS − HY OAS", ccc_hy, "bp", 20, "abs", "daily_trading",
         ["fred:BAMLH0A3HYC", "fred:BAMLH0A0HYM2"], "credit_spreads"),
    ]
    for did, label, rows, unit, window, change, cadence, inputs, family in derived_specs:
        st = series_stats(rows, window, change)
        stats[did] = st
        series[did] = rows
        indicators.append({"id": did, "label": label, "family": family, "unit": unit, "cadence": cadence,
                           "source": "Derived", "inputs": inputs, **st,
                           "status": "observed" if st.get("latest") is not None else "inputs_missing"})
        observations.append(Observation(id=f"fi:{did}", metric=did, label=label, value=st.get("latest"), unit=unit,
                                        source_id="fi_engine", observed_at=st.get("date"), kind="derived",
                                        cadence=cadence, derived_from=inputs, family=family))

    # Crypto liquidity from Emily's snapshot (reused, not refetched).
    stable = emily.get("stablecoins") or {}
    updated = emily.get("updated_at")
    indicators.append({"id": "stablecoin_supply", "label": "USD stablecoin supply", "family": "crypto_liquidity",
                       "unit": "USD", "cadence": "crypto_24x7", "source": "DefiLlama via Emily",
                       "latest": stable.get("supply_usd"), "change": stable.get("change_7d_pct"), "change_unit": "% (7d)",
                       "date": updated, "status": "observed" if stable.get("supply_usd") else "missing",
                       "note": "DefiLlama does not timestamp the total; Emily's snapshot time is used."})
    ff = farside_flows(farside)
    indicators.append({"id": "etf_flows", "label": "US spot BTC ETF net flows (latest session)", "family": "crypto_liquidity",
                       "unit": "USD m", "cadence": "manual", "source": "Farside (manual research CSV)", **ff,
                       "status": "observed" if ff.get("latest") is not None else "missing",
                       "note": "Transcribed by hand into research/; not refreshed automatically."})
    observations.append(Observation(id="farside:btc_etf_total", metric="btc_etf_flow_usd_m", label="BTC ETF net flow (latest session)",
                                    value=ff.get("latest"), unit="USD m", source_id="farside_manual", observed_at=ff.get("date"),
                                    cadence="manual", family="crypto_liquidity"))
    if depth and depth.get("bid_depth_2pct_usd") is not None:
        indicators.append({"id": "market_depth", "label": "BTC order-book depth ±2% (OKX BTC-USDT)", "family": "market_depth",
                           "unit": "USD", "cadence": "crypto_24x7", "source": "OKX public order book", "latest": depth.get("bid_depth_2pct_usd"),
                           "ask_depth_2pct_usd": depth.get("ask_depth_2pct_usd"), "date": depth.get("as_of"), "status": "observed",
                           "note": "Single venue. Aggregate depth across venues is unavailable from free sources."})
    else:
        indicators.append({"id": "market_depth", "label": "BTC order-book depth ±2%", "family": "market_depth",
                           "status": "unavailable" if not depth else "fetch_failed",
                           "reason": "OKX order book not fetched in this run." if not depth else depth.get("error")})
    observations.append(Observation(id="okx:btc_depth_2pct", metric="btc_bid_depth_2pct_usd", label="BTC bid depth within 2% (OKX)",
                                    value=(depth or {}).get("bid_depth_2pct_usd"), unit="USD", source_id="okx",
                                    observed_at=(depth or {}).get("as_of"), cadence="crypto_24x7", family="market_depth"))

    def st(key: str, field: str = "latest") -> float | None:
        return (stats.get(key) or {}).get(field)

    macro = emily.get("macro") or {}

    # Yen carry risk: fast yen strength, rising JGB yields and a narrowing US–Japan spread.
    us_jp_monthly: list[tuple[date, float]] = []
    jgb = series.get("jgb_10y", [])
    for d, v in jgb:
        us = _on_or_before(series.get("ust_10y", []), d)
        if us is not None:
            us_jp_monthly.append((d, us - v))
    us_jp_change = (us_jp_monthly[-1][1] - us_jp_monthly[-13][1]) if len(us_jp_monthly) > 12 else None
    yen = composite("Yen carry-trade risk", [
        ("USD/JPY 20-observation change (yen strength raises risk)",
         clamp01(-st("usd_jpy", "change") / 5.0) if st("usd_jpy", "change") is not None else None, 40,
         f"{st('usd_jpy', 'change'):+.2f}%" if st("usd_jpy", "change") is not None else "missing"),
        ("JGB 10y 3-month change",
         clamp01(st("jgb_10y", "change") / 50.0) if st("jgb_10y", "change") is not None else None, 30,
         f"{st('jgb_10y', 'change'):+.0f} bp" if st("jgb_10y", "change") is not None else "missing"),
        ("US–Japan 10y spread, 12-month change (narrowing raises risk)",
         clamp01(-us_jp_change / 1.0) if us_jp_change is not None else None, 30,
         f"{us_jp_change * 100:+.0f} bp" if us_jp_change is not None else "missing"),
    ])

    dollar_5 = (macro.get("dollar") or {}).get("change_5obs_pct")
    liquidity = composite("Liquidity tightness", [
        ("Net liquidity, 13-week change", clamp01(0.5 - st("net_liquidity", "change") / 10.0) if st("net_liquidity", "change") is not None else None,
         25, f"{st('net_liquidity', 'change'):+.2f}%" if st("net_liquidity", "change") is not None else "missing"),
        ("SOFR − IORB (5-obs average)", clamp01((mean(v for _, v in sofr_iorb[-5:]) + 5) / 15.0) if sofr_iorb else None, 15,
         f"{mean(v for _, v in sofr_iorb[-5:]):+.1f} bp" if sofr_iorb else "missing"),
        ("10-year yield, 1-year percentile", (st("ust_10y", "percentile_1y") / 100.0) if st("ust_10y", "percentile_1y") is not None else None, 15,
         f"{st('ust_10y', 'percentile_1y'):.0f}th pct" if st("ust_10y", "percentile_1y") is not None else "missing"),
        ("Broad dollar, 5-obs change (Emily)", clamp01(0.5 + dollar_5 / 4.0) if dollar_5 is not None else None, 10,
         f"{dollar_5:+.2f}%" if dollar_5 is not None else "missing"),
        ("Stablecoin supply, 7-day change (Emily)", clamp01(0.5 - stable["change_7d_pct"] / 2.0) if stable.get("change_7d_pct") is not None else None,
         15, f"{stable['change_7d_pct']:+.2f}%" if stable.get("change_7d_pct") is not None else "missing"),
        ("US M2, 3-month change", clamp01(0.5 - st("us_m2", "change") / 4.0) if st("us_m2", "change") is not None else None, 10,
         f"{st('us_m2', 'change'):+.2f}%" if st("us_m2", "change") is not None else "missing"),
        ("Yen carry-trade risk", yen["score"] / 100.0 if yen["score"] is not None else None, 10,
         f"{yen['score']}/100" if yen["score"] is not None else "withheld"),
    ])

    hy, ccc = st("hy_oas"), st("ccc_oas")
    credit_level = composite("Credit stress level", [
        ("HY OAS level", clamp01((hy - 2.5) / 5.0) if hy is not None else None, 35, f"{hy:.2f}%" if hy is not None else "missing"),
        ("CCC OAS level", clamp01((ccc - 6.0) / 10.0) if ccc is not None else None, 25, f"{ccc:.2f}%" if ccc is not None else "missing"),
        ("CCC − HY gap, 1-year percentile", st("ccc_minus_hy", "percentile_1y") / 100.0 if st("ccc_minus_hy", "percentile_1y") is not None else None,
         20, f"{st('ccc_minus_hy', 'percentile_1y'):.0f}th pct" if st("ccc_minus_hy", "percentile_1y") is not None else "missing"),
        ("Bank CDS", None, 10, "unavailable: paid data"),
        ("Private credit defaults", None, 10, "unavailable: no free timely series"),
    ])

    vix_level = st("vix") if st("vix") is not None else (macro.get("vix") or {}).get("value")
    max_sofr_iorb = max((v for _, v in sofr_iorb[-5:]), default=None) if sofr_iorb else None
    velocity = composite("Credit and funding stress velocity", [
        ("HY OAS 20-obs change", clamp01(st("hy_oas", "change") / 100.0) if st("hy_oas", "change") is not None else None, 30,
         f"{st('hy_oas', 'change'):+.0f} bp" if st("hy_oas", "change") is not None else "missing"),
        ("CCC OAS 20-obs change", clamp01(st("ccc_oas", "change") / 250.0) if st("ccc_oas", "change") is not None else None, 20,
         f"{st('ccc_oas', 'change'):+.0f} bp" if st("ccc_oas", "change") is not None else "missing"),
        ("VIX level", clamp01((vix_level - 15.0) / 25.0) if vix_level is not None else None, 20,
         f"{vix_level:.2f}" if vix_level is not None else "missing"),
        ("SOFR − IORB 5-day max", clamp01(max_sofr_iorb / 15.0) if max_sofr_iorb is not None else None, 15,
         f"{max_sofr_iorb:+.1f} bp" if max_sofr_iorb is not None else "missing"),
        ("USD/JPY 20-obs change (fast yen strength)", clamp01(-st("usd_jpy", "change") / 6.0) if st("usd_jpy", "change") is not None else None, 15,
         f"{st('usd_jpy', 'change'):+.2f}%" if st("usd_jpy", "change") is not None else "missing"),
    ])

    scores = emily.get("scores") or {}
    emily_vul, emily_act = scores.get("vulnerability"), scores.get("active")
    vul_values = [v for v in (liquidity["score"], credit_level["score"], emily_vul) if v is not None]
    act_values = [v for v in (velocity["score"], emily_act) if v is not None]
    vul_max = max(vul_values) if vul_values else None
    act_max = max(act_values) if act_values else None
    if act_max is None or vul_max is None:
        state = "Insufficient evidence to separate vulnerability from active stress"
    elif act_max >= 60:
        state = "Active stress: realized stress is visible across funding, credit or volatility"
    elif act_max >= 40:
        state = "Stress building: some realized stress, not yet synchronized"
    elif vul_max >= 60:
        state = "Vulnerable, not in active crisis"
    elif vul_max >= 40:
        state = "Moderately vulnerable; realized stress is limited"
    else:
        state = "Low vulnerability and little realized stress on available evidence"

    return {
        "indicators": indicators,
        "scores": {"liquidity_tightness": liquidity, "credit_level": credit_level,
                   "credit_funding_velocity": velocity, "yen_carry_risk": yen},
        "vulnerability_vs_active": {
            "vulnerability": {"liquidity_tightness": liquidity["score"], "credit_level": credit_level["score"],
                              "emily_vulnerability": emily_vul},
            "active": {"credit_funding_velocity": velocity["score"], "emily_active_panic": emily_act},
            "state": state,
            "rule": ("Vulnerability = structure that could transmit a shock (levels). Active stress = realized, fast "
                     "changes (velocity). Neither is a crash probability."),
        },
        "threshold_note": THRESHOLD_NOTE,
        "observations": observations,
        "series": {k: v for k, v in series.items()},
        "stats": stats,
    }
