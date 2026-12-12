"""BTC cycle analysis, technical state, cross-asset correlation and crisis windows.

Everything here is computed from the stored daily series. Cycle boundaries come from the data
with a disclosed rule; no peak, trough or drawdown is typed in by hand.
"""

from __future__ import annotations

import math
from datetime import date, timedelta
from typing import Any, Sequence

from .common import iso, mean, pearson, percentile, stdev

HALVINGS = [date(2012, 11, 28), date(2016, 7, 9), date(2020, 5, 11), date(2024, 4, 20)]

# Historical stress windows. Dates are the commonly cited start and end of each episode; the
# market moves inside each window are computed from the stored series, not typed in.
CRISIS_WINDOWS = [
    {"id": "covid-2020", "name": "COVID-19 liquidity shock", "start": "2020-02-19", "end": "2020-03-23",
     "basis": "S&P 500 pre-crisis high to March 2020 low"},
    {"id": "tightening-2022", "name": "2022 rate-tightening bear market", "start": "2022-01-03", "end": "2022-10-12",
     "basis": "S&P 500 January 2022 high to October 2022 low"},
    {"id": "terra-2022", "name": "Terra/UST collapse", "start": "2022-05-07", "end": "2022-05-13",
     "basis": "UST de-peg to LUNA collapse"},
    {"id": "ftx-2022", "name": "FTX collapse", "start": "2022-11-06", "end": "2022-11-21",
     "basis": "Exchange run to post-bankruptcy BTC low"},
    {"id": "svb-2023", "name": "US regional bank failures", "start": "2023-03-08", "end": "2023-03-13",
     "basis": "Silicon Valley Bank capital raise to deposit backstop"},
    {"id": "yen-carry-2024", "name": "Yen carry-trade unwind", "start": "2024-07-31", "end": "2024-08-05",
     "basis": "Bank of Japan hike to the 5 August 2024 selloff"},
    {"id": "oct10-2025", "name": "10 October 2025 liquidation cascade", "start": "2025-10-09", "end": "2025-10-10",
     "basis": "Documented in the 2026 October Files case; daily closes understate the intraday wick"},
]


def sma(values: Sequence[float], n: int) -> list[float | None]:
    out: list[float | None] = [None] * len(values)
    running = 0.0
    for i, v in enumerate(values):
        running += v
        if i >= n:
            running -= values[i - n]
        if i >= n - 1:
            out[i] = running / n
    return out


def ema(values: Sequence[float], n: int) -> list[float | None]:
    out: list[float | None] = [None] * len(values)
    if len(values) < n:
        return out
    k = 2.0 / (n + 1)
    prev = sum(values[:n]) / n
    out[n - 1] = prev
    for i in range(n, len(values)):
        prev = values[i] * k + prev * (1 - k)
        out[i] = prev
    return out


def rsi(values: Sequence[float], n: int = 14) -> list[float | None]:
    """Wilder's RSI."""
    out: list[float | None] = [None] * len(values)
    if len(values) <= n:
        return out
    gains = losses = 0.0
    for i in range(1, n + 1):
        change = values[i] - values[i - 1]
        gains += max(change, 0.0)
        losses += max(-change, 0.0)
    avg_gain, avg_loss = gains / n, losses / n
    out[n] = 100.0 if avg_loss == 0 else 100.0 - 100.0 / (1 + avg_gain / avg_loss)
    for i in range(n + 1, len(values)):
        change = values[i] - values[i - 1]
        avg_gain = (avg_gain * (n - 1) + max(change, 0.0)) / n
        avg_loss = (avg_loss * (n - 1) + max(-change, 0.0)) / n
        out[i] = 100.0 if avg_loss == 0 else 100.0 - 100.0 / (1 + avg_gain / avg_loss)
    return out


def macd(values: Sequence[float], fast: int = 12, slow: int = 26, signal: int = 9) -> dict[str, float | None]:
    ef, es = ema(values, fast), ema(values, slow)
    line = [f - s if f is not None and s is not None else None for f, s in zip(ef, es)]
    valid = [v for v in line if v is not None]
    sig_series = ema(valid, signal) if len(valid) >= signal else []
    sig = sig_series[-1] if sig_series else None
    last = line[-1] if line else None
    prev_hist = None
    if len(sig_series) >= 2 and sig_series[-2] is not None and len(valid) >= 2:
        prev_hist = valid[-2] - sig_series[-2]
    hist = last - sig if last is not None and sig is not None else None
    return {"line": last, "signal": sig, "histogram": hist, "histogram_prev": prev_hist}


def realized_vol(prices: Sequence[float], window: int) -> float | None:
    """Annualized (365-day) realized volatility of daily log returns over the last `window` days."""
    if len(prices) < window + 1:
        return None
    tail = prices[-(window + 1):]
    rets = [math.log(tail[i] / tail[i - 1]) for i in range(1, len(tail))]
    sd = stdev(rets)
    return sd * math.sqrt(365.0) if sd is not None else None


def drawdown_episodes(series: Sequence[tuple[date, float]]) -> list[dict[str, Any]]:
    """Split the series into ATH-to-next-ATH episodes and measure each episode's deepest close."""
    episodes = []
    if not series:
        return episodes
    peak_day, peak = series[0]
    trough_day, trough = series[0]
    for day, price in series[1:]:
        if price > peak:
            if trough < peak:
                episodes.append({"peak_date": peak_day, "peak": peak, "trough_date": trough_day, "trough": trough,
                                 "drawdown": trough / peak - 1.0, "recovered_date": day, "open": False})
            peak_day, peak = day, price
            trough_day, trough = day, price
        elif price < trough:
            trough_day, trough = day, price
    last_day, last = series[-1]
    episodes.append({"peak_date": peak_day, "peak": peak, "trough_date": trough_day, "trough": trough,
                     "drawdown": trough / peak - 1.0, "recovered_date": None, "open": True,
                     "current_date": last_day, "current": last})
    return episodes


def epoch_of(day: date) -> int:
    return sum(1 for h in HALVINGS if day >= h)


def relief_rallies(segment: Sequence[tuple[date, float]], threshold: float = 0.20) -> list[dict[str, Any]]:
    """Zig-zag rallies inside a bear segment: a rise of `threshold` from a local low that ends
    when price falls `threshold` from the rally high (or the segment ends)."""
    rallies = []
    if len(segment) < 2:
        return rallies
    low_day, low = segment[0]
    in_rally = False
    high_day, high = segment[0]
    for day, price in segment[1:]:
        if not in_rally:
            if price < low:
                low_day, low = day, price
            elif price >= low * (1 + threshold):
                in_rally = True
                high_day, high = day, price
        else:
            if price > high:
                high_day, high = day, price
            elif price <= high * (1 - threshold):
                rallies.append({"start_date": iso(low_day), "start": low, "end_date": iso(high_day), "end": high,
                                "gain": high / low - 1.0, "days": (high_day - low_day).days, "complete": True})
                in_rally = False
                low_day, low = day, price
    if in_rally:
        rallies.append({"start_date": iso(low_day), "start": low, "end_date": iso(high_day), "end": high,
                        "gain": high / low - 1.0, "days": (high_day - low_day).days, "complete": False})
    return rallies


def cycle_analysis(series: Sequence[tuple[date, float]], major: float = -0.5) -> dict[str, Any]:
    """Cycle bear markets = the deepest >=50% ATH-to-trough episode whose peak falls in each
    halving epoch. The current open episode is analysed separately and never counted as complete."""
    if len(series) < 400:
        return {"available": False, "reason": "fewer than 400 daily observations"}
    episodes = drawdown_episodes(series)
    by_epoch: dict[int, dict[str, Any]] = {}
    for ep in episodes:
        if ep["drawdown"] > major:
            continue
        e = epoch_of(ep["peak_date"])
        if e not in by_epoch or ep["drawdown"] < by_epoch[e]["drawdown"]:
            by_epoch[e] = ep
    index = {d: i for i, (d, _) in enumerate(series)}
    cycles = []
    for e in sorted(by_epoch):
        ep = by_epoch[e]
        start = index[ep["peak_date"]]
        end_day = ep.get("current_date") if ep["open"] else ep["trough_date"]
        end = index[end_day]
        segment = series[start:end + 1]
        path = [[(d - ep["peak_date"]).days, round((p / ep["peak"] - 1.0) * 100, 2)] for d, p in segment[::3]]
        if path and path[-1][0] != (segment[-1][0] - ep["peak_date"]).days:
            d, p = segment[-1]
            path.append([(d - ep["peak_date"]).days, round((p / ep["peak"] - 1.0) * 100, 2)])
        cycles.append({
            "epoch": e,
            "label": f"{ep['peak_date'].year} peak",
            "peak_date": iso(ep["peak_date"]), "peak": ep["peak"],
            "trough_date": iso(ep["trough_date"]), "trough": ep["trough"],
            "drawdown_pct": round(ep["drawdown"] * 100, 2),
            "days_peak_to_trough": (ep["trough_date"] - ep["peak_date"]).days,
            "recovered_date": iso(ep["recovered_date"]),
            "open": ep["open"],
            "relief_rallies": relief_rallies(series[start:index[ep["trough_date"]] + 1] if not ep["open"] else segment),
            "path": path,
        })
    completed = [c for c in cycles if not c["open"]]
    current_ep = episodes[-1]
    last_day, last_price = series[-1]
    current = {
        "peak_date": iso(current_ep["peak_date"]), "peak": current_ep["peak"],
        "low_so_far_date": iso(current_ep["trough_date"]), "low_so_far": current_ep["trough"],
        "price": last_price, "as_of": iso(last_day),
        "drawdown_pct": round((last_price / current_ep["peak"] - 1.0) * 100, 2),
        "max_drawdown_pct": round(current_ep["drawdown"] * 100, 2),
        "days_since_peak": (last_day - current_ep["peak_date"]).days,
        "days_peak_to_low_so_far": (current_ep["trough_date"] - current_ep["peak_date"]).days,
        "is_cycle_bear": current_ep["drawdown"] <= major,
    }
    stats: dict[str, Any] = {"completed_cycles": len(completed)}
    if completed:
        dds = sorted(c["drawdown_pct"] for c in completed)
        days = sorted(c["days_peak_to_trough"] for c in completed)
        rally_gains = sorted(r["gain"] * 100 for c in completed for r in c["relief_rallies"] if r["complete"])
        rally_days = sorted(r["days"] for c in completed for r in c["relief_rallies"] if r["complete"])
        stats.update({
            "drawdown_pct": {"shallowest": dds[-1], "median": percentile(dds, 0.5), "deepest": dds[0]},
            "days_peak_to_trough": {"min": days[0], "median": percentile(days, 0.5), "max": days[-1]},
            "relief_rallies": {"count": len(rally_gains),
                               "median_gain_pct": percentile(rally_gains, 0.5),
                               "max_gain_pct": rally_gains[-1] if rally_gains else None,
                               "median_days": percentile(rally_days, 0.5)},
        })
        deepest, shallowest = dds[0], dds[-1]
        cd = current["max_drawdown_pct"]
        current["depth_vs_history"] = (
            "deeper than every completed cycle bear" if cd < deepest else
            "inside the completed-cycle range" if cd <= shallowest else
            "shallower than every completed cycle bear")
        cdays = current["days_since_peak"]
        current["timing_vs_history"] = (
            "beyond the longest completed peak-to-trough interval" if cdays > days[-1] else
            "inside the completed-cycle interval range" if cdays >= days[0] else
            "earlier than the shortest completed peak-to-trough interval")
        current["analog_trough_levels"] = [
            {"cycle": c["label"], "drawdown_pct": c["drawdown_pct"],
             "level": round(current_ep["peak"] * (1 + c["drawdown_pct"] / 100.0), 2),
             "already_breached": last_price <= current_ep["peak"] * (1 + c["drawdown_pct"] / 100.0)}
            for c in completed
        ]
        current["analog_timing_windows"] = [
            {"cycle": c["label"], "days": c["days_peak_to_trough"],
             "date": iso(current_ep["peak_date"] + timedelta(days=c["days_peak_to_trough"])),
             "passed": cdays > c["days_peak_to_trough"]}
            for c in completed
        ]
    return {
        "available": True,
        "rule": ("Cycle bear = deepest close-to-close drawdown of at least 50% from an all-time high whose "
                 "peak falls in each halving epoch (epochs start 2012-11-28, 2016-07-09, 2020-05-11, 2024-04-20)."),
        "sample_warning": f"{len(completed)} completed cycle bears. That is a description of history, not a sample "
                          "large enough to estimate a timing or depth distribution.",
        "cycles": cycles,
        "current": current,
        "stats": stats,
    }


def technical_state(series: Sequence[tuple[date, float]]) -> dict[str, Any]:
    prices = [p for _, p in series]
    if len(prices) < 210:
        return {"available": False, "reason": "fewer than 210 daily observations"}
    s50, s200 = sma(prices, 50), sma(prices, 200)
    s1400 = sma(prices, 1400) if len(prices) >= 1400 else [None]
    r = rsi(prices, 14)
    m = macd(prices)
    last = prices[-1]
    ath = max(prices)
    below = [i for i in range(len(prices) - 60, len(prices)) if s200[i] is not None and prices[i] < s200[i]]
    above_now = s200[-1] is not None and last > s200[-1]
    out = {
        "available": True,
        "as_of": iso(series[-1][0]),
        "price": last,
        "ath": ath,
        "drawdown_from_ath_pct": (last / ath - 1.0) * 100,
        "sma50": s50[-1], "sma200": s200[-1], "sma200w": s1400[-1],
        "sma200_slope_20d_pct": ((s200[-1] / s200[-21] - 1.0) * 100) if s200[-21] else None,
        "price_vs_sma200_pct": (last / s200[-1] - 1.0) * 100 if s200[-1] else None,
        "sma50_vs_sma200_pct": (s50[-1] / s200[-1] - 1.0) * 100 if s50[-1] and s200[-1] else None,
        "reclaimed_sma200_last_60d": bool(above_now and below),
        "rsi14": r[-1],
        "macd": m,
        "momentum_7d_pct": (last / prices[-8] - 1.0) * 100,
        "momentum_30d_pct": (last / prices[-31] - 1.0) * 100,
        "momentum_90d_pct": (last / prices[-91] - 1.0) * 100,
        "vol30": realized_vol(prices, 30), "vol90": realized_vol(prices, 90), "vol365": realized_vol(prices, 365),
        "low_30d": min(prices[-30:]), "low_90d": min(prices[-90:]),
        "rebound_from_90d_low_pct": (last / min(prices[-90:]) - 1.0) * 100,
    }
    return out


def volume_divergence(prices: Sequence[tuple[date, float]], volumes: Sequence[tuple[date, float]]) -> dict[str, Any]:
    vol_by_day = {d: v for d, v in volumes}
    rows = [(d, p, vol_by_day[d]) for d, p in prices if d in vol_by_day]
    if len(rows) < 95:
        return {"available": False, "reason": "fewer than 95 days of matched price and volume"}
    v20 = mean(v for _, _, v in rows[-20:])
    v90 = mean(v for _, _, v in rows[-90:])
    p_change_20 = (rows[-1][1] / rows[-21][1] - 1.0) * 100
    new_low = rows[-1][1] <= min(p for _, p, _ in rows[-90:]) * 1.02
    ratio = v20 / v90 if v90 else None
    if ratio is None:
        read = "unknown"
    elif p_change_20 < 0 and ratio >= 1.2:
        read = "selling on rising volume (pressure, possible capitulation if it climaxes)"
    elif new_low and ratio < 0.9:
        read = "new lows on shrinking volume (exhaustion or apathy; ambiguous on its own)"
    elif p_change_20 > 0 and ratio < 0.9:
        read = "rally on shrinking volume (weak participation)"
    elif p_change_20 > 0 and ratio >= 1.2:
        read = "rally on rising volume (participation broadening)"
    else:
        read = "no clear price–volume divergence"
    return {"available": True, "volume_20d_vs_90d": ratio, "price_change_20d_pct": p_change_20,
            "near_90d_low": new_low, "read": read}


def aligned_returns(a: Sequence[tuple[date, float]], b: Sequence[tuple[date, float]], b_is_level: bool = False,
                    window: int = 90) -> tuple[list[float], list[float]]:
    bd = dict(b)
    ad = dict(a)
    common = sorted(set(ad) & set(bd))
    xs, ys = [], []
    for i in range(1, len(common)):
        d0, d1 = common[i - 1], common[i]
        if ad[d0] <= 0 or ad[d1] <= 0:
            continue
        x = math.log(ad[d1] / ad[d0])
        if b_is_level:
            y = bd[d1] - bd[d0]
        else:
            if bd[d0] <= 0 or bd[d1] <= 0:
                continue
            y = math.log(bd[d1] / bd[d0])
        xs.append(x)
        ys.append(y)
    return xs[-window:], ys[-window:]


def cross_asset_correlations(btc: Sequence[tuple[date, float]], others: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """others: name -> {"series": [(date, value)], "level": bool, "label": str}."""
    rows = []
    for name, spec in others.items():
        series = spec.get("series") or []
        entry = {"id": name, "label": spec.get("label", name), "basis": "changes" if spec.get("level") else "log returns"}
        for window in (30, 90):
            xs, ys = aligned_returns(btc, series, spec.get("level", False), window)
            entry[f"corr_{window}"] = round(pearson(xs, ys), 3) if len(xs) >= max(20, window // 2) and pearson(xs, ys) is not None else None
            entry[f"n_{window}"] = len(xs)
        rows.append(entry)
    return rows


def _value_on_or_before(series: Sequence[tuple[date, float]], day: date) -> tuple[date, float] | None:
    best = None
    for d, v in series:
        if d <= day:
            best = (d, v)
        else:
            break
    return best


def crisis_windows(series_map: dict[str, Sequence[tuple[date, float]]]) -> list[dict[str, Any]]:
    """Measure each historical stress window from whatever stored series cover it."""
    out = []
    for window in CRISIS_WINDOWS:
        start, end = date.fromisoformat(window["start"]), date.fromisoformat(window["end"])
        entry = dict(window)
        moves = {}
        for name, series in series_map.items():
            if not series or series[0][0] > start or series[-1][0] < end:
                moves[name] = None
                continue
            first = _value_on_or_before(series, start)
            last = _value_on_or_before(series, end)
            inside = [v for d, v in series if start <= d <= end]
            if not first or not last or not inside:
                moves[name] = None
                continue
            if name in ("hy_oas", "ccc_oas", "vix"):
                moves[name] = {"change": round(last[1] - first[1], 3), "peak": round(max(inside), 3), "unit": "level change"}
            else:
                running_peak, worst = first[1], 0.0
                for v in inside:
                    running_peak = max(running_peak, v)
                    worst = min(worst, v / running_peak - 1.0)
                moves[name] = {"change_pct": round((last[1] / first[1] - 1.0) * 100, 2),
                               "max_drawdown_pct": round(worst * 100, 2), "unit": "percent (daily closes)"}
        entry["moves"] = moves
        out.append(entry)
    return out
