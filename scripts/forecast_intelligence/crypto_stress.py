"""F. Cryptocurrency Valuation and Stress Testing Engine.

Registry-driven: an asset is added by describing it in research/forecast-intelligence/assets.json.
The stress matrix is conditional (it answers "if BTC were at X under liquidity condition Y") and
carries no probabilities. Unconditional probabilities come only from the asset's own price models.
No BTC beta is treated as fixed: the matrix uses the spread of observed rolling betas.
"""

from __future__ import annotations

import math
from datetime import date, datetime, timedelta
from typing import Any, Sequence

from .common import iso, parse_day, percentile, percentile_rank

LIQUIDITY_CONDITIONS = {
    "normal": {"label": "Normal liquidity", "band": ("q25", "q75"),
               "meaning": "Asset-specific moves in the middle half of their history."},
    "tightening": {"label": "Tightening", "band": ("q10", "q50"),
                   "meaning": "Asset-specific underperformance between the 10th percentile and the median."},
    "stressed": {"label": "Stressed", "band": ("q05", "q25"),
                 "meaning": "Asset-specific underperformance between the 5th and 25th percentiles."},
    "crisis": {"label": "Crisis", "band": ("q01", "q10"),
               "meaning": "Asset-specific underperformance between the 1st and 10th percentiles."},
}
BTC_LEVEL_RATIOS = (1.25, 1.0, 0.85, 0.7, 0.55, 0.4)


# ----------------------------------------------------------------------------- tokenomics
def vested(amount: float, cliff_end: date, vest_end: date, day: date) -> float:
    """Linear daily vesting that starts at the cliff and finishes at vest_end."""
    if day < cliff_end:
        return 0.0
    if day >= vest_end:
        return amount
    return amount * (day - cliff_end).days / (vest_end - cliff_end).days


def unlock_projection(tokenomics: dict[str, Any], today: date, horizons: Sequence[int] = (30, 90, 365)) -> dict[str, Any]:
    supply = tokenomics["tge_total_supply"]
    rows = []
    for alloc in tokenomics.get("vesting", []):
        amount = supply * alloc["share_of_tge_supply"]
        cliff, end = date.fromisoformat(alloc["cliff_end"]), date.fromisoformat(alloc["vest_end"])
        unlocked = vested(amount, cliff, end, today)
        row = {"label": alloc["label"], "allocation": amount, "unlocked": unlocked, "locked": amount - unlocked,
               "cliff_end": alloc["cliff_end"], "vest_end": alloc["vest_end"]}
        for h in horizons:
            row[f"next_{h}d"] = vested(amount, cliff, end, today + timedelta(days=h)) - unlocked
        rows.append(row)
    total = {"locked": sum(r["locked"] for r in rows)}
    for h in horizons:
        total[f"next_{h}d"] = sum(r[f"next_{h}d"] for r in rows)
    return {"schedule": rows, "total": total, "basis": "Linear daily vesting between cliff end and vest end, from the documented schedule."}


# ----------------------------------------------------------------------------- history helpers
def aligned_log_returns(asset: Sequence[tuple[date, float]], btc: Sequence[tuple[date, float]]) -> list[tuple[date, float, float]]:
    bd = dict(btc)
    rows = [(d, p, bd[d]) for d, p in asset if d in bd and p > 0 and bd[d] > 0]
    out = []
    for i in range(1, len(rows)):
        d, p, b = rows[i]
        _, p0, b0 = rows[i - 1]
        if (d - rows[i - 1][0]).days == 1:
            out.append((d, math.log(p / p0), math.log(b / b0)))
    return out


def _ols_slope(xs: Sequence[float], ys: Sequence[float]) -> float | None:
    n = len(xs)
    if n < 20:
        return None
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx <= 0:
        return None
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx


def rolling_betas(pairs: Sequence[tuple[date, float, float]], window: int = 90, step: int = 7) -> dict[str, list[float]]:
    down, up, allb = [], [], []
    for end in range(window, len(pairs) + 1, step):
        chunk = pairs[end - window:end]
        dn = [(b, a) for _, a, b in chunk if b < 0]
        upc = [(b, a) for _, a, b in chunk if b > 0]
        s_all = _ols_slope([b for _, _, b in chunk], [a for _, a, _ in chunk])
        s_dn = _ols_slope([x for x, _ in dn], [y for _, y in dn])
        s_up = _ols_slope([x for x, _ in upc], [y for _, y in upc])
        if s_all is not None:
            allb.append(s_all)
        if s_dn is not None:
            down.append(s_dn)
        if s_up is not None:
            up.append(s_up)
    return {"down": sorted(down), "up": sorted(up), "all": sorted(allb)}


def stress_params(asset: Sequence[tuple[date, float]], btc: Sequence[tuple[date, float]], h: int = 30,
                  min_days: int = 120) -> dict[str, Any]:
    pairs = aligned_log_returns(asset, btc)
    if len(pairs) < min_days:
        return {"available": False, "reason": f"only {len(pairs)} matched daily returns (need {min_days})"}
    betas = rolling_betas(pairs)
    if len(betas["down"]) < 3 or len(betas["up"]) < 3:
        return {"available": False, "reason": "too few rolling windows to estimate a beta range"}
    beta_mid = percentile(betas["all"], 0.5)
    resid = []
    for i in range(0, len(pairs) - h + 1):
        ra = sum(a for _, a, _ in pairs[i:i + h])
        rb = sum(b for _, _, b in pairs[i:i + h])
        resid.append(ra - beta_mid * rb)
    resid.sort()
    q = {f"q{int(p * 100):02d}": percentile(resid, p) for p in (0.01, 0.05, 0.10, 0.25, 0.50, 0.75)}
    return {
        "available": True, "horizon_days": h, "matched_days": len(pairs),
        "first_date": iso(pairs[0][0]), "last_date": iso(pairs[-1][0]),
        "beta_down": [percentile(betas["down"], 0.25), percentile(betas["down"], 0.5), percentile(betas["down"], 0.75)],
        "beta_up": [percentile(betas["up"], 0.25), percentile(betas["up"], 0.5), percentile(betas["up"], 0.75)],
        "beta_all_median": beta_mid, "rolling_windows": len(betas["all"]),
        "residual_quantiles": q,
        "method": ("Rolling 90-day OLS betas on down days and up days separately (25th–75th percentile range), "
                   "plus 30-day residual moves after removing the median beta. Liquidity conditions select a "
                   "residual band; they are scenario labels, not forecasts."),
    }


def stress_range(params: dict[str, Any], x0: float, btc0: float, btc_level: float, condition: str) -> tuple[float, float]:
    """Conditional price range for the asset if BTC is at btc_level under `condition`. Mirrored in public/fi-stress.js."""
    r = math.log(btc_level / btc0)
    betas = params["beta_down"] if r < 0 else params["beta_up"]
    moves = (betas[0] * r, betas[2] * r)
    lo_key, hi_key = LIQUIDITY_CONDITIONS[condition]["band"]
    q = params["residual_quantiles"]
    low = min(moves) + q[lo_key]
    high = max(moves) + q[hi_key]
    if high < low:
        low, high = high, low
    return x0 * math.exp(low), x0 * math.exp(high)


def nice_level(value: float) -> float:
    if value <= 0:
        return value
    mag = 10 ** (math.floor(math.log10(value)) - 1)
    return round(value / mag) * mag


def stress_matrix(params: dict[str, Any], x0: float, btc0: float, extra_levels: Sequence[float] = (),
                  btc_touch_probability: Any = None) -> dict[str, Any]:
    levels = sorted({nice_level(btc0 * r) for r in BTC_LEVEL_RATIOS} | {float(x) for x in extra_levels}, reverse=True)
    rows = []
    for lvl in levels:
        cells = {}
        for cond in LIQUIDITY_CONDITIONS:
            lo, hi = stress_range(params, x0, btc0, lvl, cond)
            cells[cond] = {"low": lo, "high": hi}
        is_ref = abs(lvl / btc0 - 1) < 0.02
        row = {"btc_level": lvl, "btc_change_pct": (lvl / btc0 - 1) * 100, "cells": cells, "is_reference": is_ref}
        if btc_touch_probability is not None and not is_ref:
            row["btc_reach_probability_90d"] = btc_touch_probability(lvl)
            row["btc_reach_probability_kind"] = "unconditional model probability that BTC closes at or beyond this level within 90 days (uncalibrated)"
        rows.append(row)
    return {"rows": rows, "conditions": {k: {"label": v["label"], "meaning": v["meaning"]} for k, v in LIQUIDITY_CONDITIONS.items()},
            "reference": {"asset_price": x0, "btc_price": btc0},
            "kind": "conditional_ranges_not_probabilities",
            "reading": "Each cell answers: if BTC were at this level, where would the asset plausibly trade over ~30 days? It does not say how likely the BTC level is."}


# ----------------------------------------------------------------------------- valuation
def max_drawdown(history: Sequence[tuple[date, float]]) -> dict[str, Any] | None:
    if not history:
        return None
    peak_d, peak = history[0]
    worst, worst_info = 0.0, None
    for d, p in history:
        if p > peak:
            peak_d, peak = d, p
        dd = p / peak - 1
        if dd < worst:
            worst, worst_info = dd, {"peak_date": iso(peak_d), "peak": peak, "trough_date": iso(d), "trough": p}
    return {"max_drawdown_pct": worst * 100, **(worst_info or {})}


def relative_performance(asset: Sequence[tuple[date, float]], btc: Sequence[tuple[date, float]], days: Sequence[int] = (30, 90, 365)) -> dict[str, Any]:
    ad, bd = dict(asset), dict(btc)
    common = sorted(set(ad) & set(bd))
    out = {}
    if not common:
        return out
    end = common[-1]
    for n in days:
        start = end - timedelta(days=n)
        if start not in ad or start not in bd:
            out[f"{n}d"] = None
            continue
        a = ad[end] / ad[start] - 1
        b = bd[end] / bd[start] - 1
        out[f"{n}d"] = {"asset_pct": a * 100, "btc_pct": b * 100, "relative_pct": ((1 + a) / (1 + b) - 1) * 100}
    return out


def valuation(cfg: dict[str, Any], market: dict[str, Any] | None, history: Sequence[tuple[date, float]],
              btc_history: Sequence[tuple[date, float]], depth: dict[str, Any] | None, holders: dict[str, Any] | None,
              comparables: Sequence[dict[str, Any]], today: date) -> dict[str, Any]:
    m = market or {}
    price = m.get("current_price")
    circ, total, maxs = m.get("circulating_supply"), m.get("total_supply"), m.get("max_supply")
    mcap = price * circ if price and circ else None
    fdv = price * (maxs or total) if price and (maxs or total) else None
    vol = m.get("total_volume")
    out: dict[str, Any] = {
        "asset": cfg["symbol"], "price": price, "price_as_of": m.get("last_updated"),
        "circulating_supply": circ, "total_supply": total, "max_supply": maxs,
        "market_cap": mcap, "market_cap_reported": m.get("market_cap"), "fdv": fdv,
        "mcap_to_fdv": mcap / fdv if mcap and fdv else None,
        "spot_volume_24h": vol, "volume_to_mcap": vol / mcap if vol and mcap else None,
        "ath": m.get("ath"), "ath_date": m.get("ath_date"), "from_ath_pct": m.get("ath_change_percentage"),
        "unavailable": {},
    }
    if mcap and m.get("market_cap") and abs(mcap / m["market_cap"] - 1) > 0.02:
        out["supply_conflict"] = "Computed price × circulating supply differs from the reported market cap by more than 2%."
    tok = cfg.get("tokenomics")
    if tok:
        proj = unlock_projection(tok, today)
        out["unlocks"] = proj
        if price:
            out["unlock_value_next_90d"] = proj["total"]["next_90d"] * price
            if circ:
                out["unlock_next_90d_pct_of_circulating"] = proj["total"]["next_90d"] / circ * 100
            if vol:
                out["unlock_next_90d_days_of_volume"] = out["unlock_value_next_90d"] / vol
        if total and circ:
            out["locked_by_supply_data"] = total - circ
            gap = abs((total - circ) - proj["total"]["locked"]) / max(proj["total"]["locked"], 1)
            out["locked_schedule_vs_supply_gap"] = gap
            if gap > 0.25:
                out["unlock_conflict"] = ("The documented vesting schedule and the live total − circulating supply differ by more "
                                          "than 25%. Treat both as unverified until reconciled.")
    if depth and depth.get("bid_depth_2pct_usd") is not None:
        out["order_book"] = depth
        if out.get("unlock_value_next_90d"):
            out["unlock_90d_vs_bid_depth"] = out["unlock_value_next_90d"] / depth["bid_depth_2pct_usd"]
    else:
        out["unavailable"]["order_book_depth"] = (depth or {}).get("error") or "OKX order book not fetched"
    if holders and holders.get("top20_share") is not None:
        out["holder_concentration"] = holders
    else:
        out["unavailable"]["holder_concentration"] = (holders or {}).get("error") or "largest token accounts not fetched"
    out["unavailable"]["exchange_reserves"] = "Exchange wallet attribution needs a paid labelling service (for example Arkham or Nansen)."
    out["unavailable"]["ecosystem_revenue"] = "No verifiable public revenue figure for the token ecosystem is configured."
    if history:
        out["history_days"] = len(history)
        out["max_drawdown_in_history"] = max_drawdown(history)
        out["relative_to_btc"] = relative_performance(history, btc_history)
    comps = []
    for c in comparables:
        cm, cf, cv = c.get("market_cap"), c.get("fully_diluted_valuation"), c.get("total_volume")
        comps.append({"id": c.get("id"), "symbol": (c.get("symbol") or "").upper(), "name": c.get("name"),
                      "market_cap": cm, "fdv": cf, "mcap_to_fdv": cm / cf if cm and cf else None,
                      "volume_to_mcap": cv / cm if cv and cm else None, "from_ath_pct": c.get("ath_change_percentage"),
                      "change_30d_pct": c.get("price_change_percentage_30d_in_currency"),
                      "change_1y_pct": c.get("price_change_percentage_1y_in_currency")})
    out["comparables"] = comps
    if comps and mcap:
        caps = [c["market_cap"] for c in comps if c["market_cap"]]
        out["mcap_percentile_vs_comparables"] = percentile_rank(caps + [mcap], mcap)
    out["comparables_caveat"] = ("Comparables are today's large meme coins: survivors. The many that failed are absent, so the "
                                 "set flatters what a meme coin's valuation can sustain.")
    return out


# ----------------------------------------------------------------------------- prior hypotheses
def evaluate_hypotheses(hyps: Sequence[dict[str, Any]], prices: dict[str, Sequence[tuple[date, float]]],
                        spot: dict[str, float | None], now: datetime, model_touch: Any = None) -> list[dict[str, Any]]:
    out = []
    for h in hyps:
        row = dict(h)
        kind = h["type"]
        asset = h["asset"]
        series = prices.get(asset) or []
        if kind == "conditional_range":
            cond = h["condition"]
            cur = spot.get(cond["asset"])
            if cur is None:
                row["status"] = "condition cannot be checked: no current price"
            else:
                met = abs(cur / cond["level"] - 1) <= cond["tolerance"]
                row["condition_status"] = {"current": cur, "met": met}
                row["status"] = "condition met" if met else "condition not met"
                px = spot.get(asset)
                if met and px is not None:
                    row["observed_price"] = px
                    row["observed_vs_ranges"] = {
                        k: ("inside" if v[0] <= px <= v[1] else "above" if px > v[1] else "below")
                        for k, v in h["ranges"].items() if isinstance(v, list) and len(v) == 2
                    }
        elif kind == "binary_touch":
            deadline = parse_day(h["deadline"])
            registered = parse_day(h["registered"])
            closes = [(d, p) for d, p in series if registered < d <= deadline]
            hit = next(((d, p) for d, p in closes if p <= h["level"]), None)
            if hit:
                row["status"] = "met on a daily close"
                row["met_on"] = iso(hit[0])
            elif series and series[-1][0] >= deadline:
                row["status"] = "not met on daily closes; intraday wick not checked"
            else:
                row["status"] = "open"
            if model_touch is not None and row["status"] == "open" and now.date() < deadline and spot.get(asset):
                row["model_comparison"] = model_touch(asset, h["level"], (deadline - now.date()).days)
        elif kind == "subjective_scenarios":
            row["status"] = "registered; not validated; revalidate before publication"
            px = spot.get(asset)
            if px:
                row["distance_from_current"] = {k: (v / px - 1) * 100 for k, v in h["levels"].items()}
            if model_touch is not None and spot.get(asset):
                end = parse_day(h["window_end"])
                start = max(now.date(), parse_day(h["window_start"]))
                if end > now.date():
                    row["model_comparison"] = model_touch(asset, h["levels"]["touch_threshold"], (end - start).days + max(0, (start - now.date()).days))
        out.append(row)
    return out
