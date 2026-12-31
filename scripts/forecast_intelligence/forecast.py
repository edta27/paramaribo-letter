"""D. Price and Timing Forecast Engines.

Two model families, both driftless so that neither builds in a bullish or bearish view:

FI-LN-1   Lognormal random walk with a blended realized volatility
          (variance weights 0.5 × 30-day, 0.3 × 90-day, 0.2 × 365-day). Barrier probabilities use the
          reflection principle with the Broadie–Glasserman–Kou correction for daily-close monitoring.
FI-FHS-1  Filtered historical simulation. Every past H-day window is rescaled by the EWMA volatility
          (λ = 0.94) known at its start, then mirrored so the pooled set has zero drift. This keeps fat
          tails and volatility clustering but deliberately drops up/down asymmetry.

The Controller publishes the equal-weight average. Parameters were fixed before any scoring and
are not tuned on outcomes. All functions take an origin index and use only data up to it.
"""

from __future__ import annotations

import bisect
import math
from datetime import date, timedelta
from typing import Any, Sequence

from .common import iso, norm_cdf, norm_ppf, percentile, stdev

HORIZONS = (30, 90)
DOWN_LEVELS = (0.9, 0.8, 0.7)
UP_LEVELS = (1.1, 1.2)
QUANTILES = (0.01, 0.05, 0.25, 0.5, 0.75, 0.95)
BGK_BETA = 0.5826
EWMA_LAMBDA = 0.94
BLEND = ((30, 0.5), (90, 0.3), (365, 0.2))
SCENARIO_BANDS = [
    ("bullish", "Bullish", 0.75, 0.95, 0.25, "Upper quarter of the model distribution; 5% of mass lies above the band's top."),
    ("base", "Base", 0.25, 0.75, 0.50, "Middle half of the model distribution."),
    ("bearish", "Bearish", 0.05, 0.25, 0.20, "Between the 5th and 25th percentiles."),
    ("severe_stress", "Severe stress", 0.01, 0.05, 0.04, "Between the 1st and 5th percentiles."),
    ("extreme_tail", "Extreme tail", None, 0.01, 0.01, "Below the 1st percentile; historical cycle-depth analogs are shown beside it."),
]


class PriceModels:
    def __init__(self, series: Sequence[tuple[date, float]], fhs_start: date | None = None, warmup: int = 30):
        self.dates = [d for d, _ in series]
        self.prices = [p for _, p in series]
        if any(p <= 0 for p in self.prices):
            raise ValueError("prices must be positive")
        self.lp = [math.log(p) for p in self.prices]
        self.n = len(self.prices)
        self.rets = [0.0] + [self.lp[i] - self.lp[i - 1] for i in range(1, self.n)]
        self.sig: list[float | None] = [None] * self.n
        if self.n > warmup + 1:
            var = sum(r * r for r in self.rets[1:warmup + 1]) / warmup
            self.sig[warmup] = math.sqrt(var)
            for i in range(warmup + 1, self.n):
                var = EWMA_LAMBDA * var + (1 - EWMA_LAMBDA) * self.rets[i] ** 2
                self.sig[i] = math.sqrt(var)
        start = warmup
        if fhs_start is not None:
            start = max(start, bisect.bisect_left(self.dates, fhs_start))
        self.fhs_start = start
        self._windows: dict[int, dict[str, list[float]]] = {}

    # ---------- shared ----------
    def blended_sigma(self, t: int) -> float | None:
        total_w, acc = 0.0, 0.0
        for window, weight in BLEND:
            if t - window < 0:
                continue
            sd = stdev(self.rets[t - window + 1:t + 1])
            if sd is None:
                continue
            acc += weight * sd * sd
            total_w += weight
        if total_w < 0.5:
            return None
        return math.sqrt(acc / total_w)

    def windows(self, h: int) -> dict[str, list[float]]:
        """Standardized end return, minimum and maximum of every h-day window (indexed by start)."""
        if h in self._windows:
            return self._windows[h]
        e, m, mx = [], [], []
        for i in range(self.n):
            if i < self.fhs_start or i + h >= self.n or self.sig[i] is None or self.sig[i] <= 0:
                e.append(math.nan); m.append(math.nan); mx.append(math.nan)
                continue
            base, s = self.lp[i], self.sig[i]
            lo = hi = 0.0
            for k in range(1, h + 1):
                v = (self.lp[i + k] - base) / s
                if v < lo:
                    lo = v
                if v > hi:
                    hi = v
            e.append((self.lp[i + h] - base) / s)
            m.append(lo)
            mx.append(hi)
        self._windows[h] = {"e": e, "m": m, "M": mx}
        return self._windows[h]

    def raw_extremes(self, h: int) -> tuple[list[float], list[float]]:
        """Unscaled log min and max of every h-day window: the climatology reference."""
        key = -h
        if key not in self._windows:
            lo_list, hi_list = [], []
            for i in range(self.n):
                if i + h >= self.n:
                    lo_list.append(math.nan); hi_list.append(math.nan)
                    continue
                seg = self.lp[i + 1:i + h + 1]
                lo_list.append(min(seg) - self.lp[i]); hi_list.append(max(seg) - self.lp[i])
            self._windows[key] = {"m": lo_list, "M": hi_list}
        w = self._windows[key]
        return w["m"], w["M"]

    def climatology_touch(self, t: int, h: int, ratio: float, start: int | None = None) -> float | None:
        """Share of all past h-day windows (finished by t) whose close crossed `ratio` × start price.
        Stored with each forecast as the no-skill reference for the Brier skill score."""
        lo, hi = self.raw_extremes(h)
        first = self.fhs_start if start is None else start
        x = math.log(ratio)
        idx = range(first, max(first, t - h + 1))
        if not idx:
            return None
        hits = sum(1 for i in idx if (lo[i] <= x if ratio < 1 else hi[i] >= x))
        return hits / len(idx)

    # ---------- FI-LN-1 ----------
    @staticmethod
    def ln_touch(spot: float, level: float, sigma_d: float, h: int) -> float:
        if level <= 0:
            return 0.0
        if level >= spot and level / spot <= 1.0:
            return 1.0
        if level < spot:
            adj = level * math.exp(-BGK_BETA * sigma_d)
            x = math.log(adj / spot)
            return min(1.0, 2.0 * norm_cdf(x / (sigma_d * math.sqrt(h))))
        adj = level * math.exp(BGK_BETA * sigma_d)
        x = math.log(adj / spot)
        return min(1.0, 2.0 * norm_cdf(-x / (sigma_d * math.sqrt(h))))

    @staticmethod
    def ln_quantile(spot: float, sigma_d: float, h: int, q: float) -> float:
        return spot * math.exp(sigma_d * math.sqrt(h) * norm_ppf(q))

    @staticmethod
    def ln_first_passage(spot: float, level: float, sigma_d: float, h: int) -> dict[str, Any]:
        """Driftless first-passage time. Quantiles are conditional on the barrier being hit within h days."""
        adj = level * math.exp((-1 if level < spot else 1) * BGK_BETA * sigma_d)
        a = abs(math.log(adj / spot)) / sigma_d
        p_h = min(1.0, 2.0 * norm_cdf(-a / math.sqrt(h)))
        if p_h <= 1e-9:
            return {"probability": p_h, "median_days": None, "q25_days": None, "q75_days": None}

        def t_at(q: float) -> float:
            z = norm_ppf(q * p_h / 2.0)
            return (a / -z) ** 2 if z < 0 else float(h)

        return {"probability": p_h, "q25_days": t_at(0.25), "median_days": t_at(0.5), "q75_days": t_at(0.75)}

    # ---------- FI-FHS-1 ----------
    def eligible(self, t: int, h: int) -> list[int]:
        w = self.windows(h)
        return [i for i in range(self.fhs_start, max(self.fhs_start, t - h + 1)) if not math.isnan(w["e"][i])]

    def fhs_touch(self, t: int, h: int, level: float, idx: list[int] | None = None) -> tuple[float | None, int]:
        s = self.sig[t]
        if s is None or s <= 0:
            return None, 0
        idx = self.eligible(t, h) if idx is None else idx
        if not idx:
            return None, 0
        w = self.windows(h)
        x = math.log(level / self.prices[t]) / s
        n = len(idx)
        if x < 0:
            hits = sum(1 for i in idx if w["m"][i] <= x) + sum(1 for i in idx if w["M"][i] >= -x)
        else:
            hits = sum(1 for i in idx if w["M"][i] >= x) + sum(1 for i in idx if w["m"][i] <= -x)
        return hits / (2 * n), n

    def fhs_quantiles(self, t: int, h: int, qs: Sequence[float], idx: list[int] | None = None) -> dict[float, float] | None:
        s = self.sig[t]
        idx = self.eligible(t, h) if idx is None else idx
        if s is None or not idx:
            return None
        w = self.windows(h)
        pool = sorted([w["e"][i] for i in idx] + [-w["e"][i] for i in idx])
        return {q: self.prices[t] * math.exp(s * percentile(pool, q)) for q in qs}

    def fhs_first_passage(self, t: int, h: int, level: float) -> dict[str, Any]:
        s = self.sig[t]
        idx = self.eligible(t, h)
        if s is None or not idx:
            return {"probability": None, "median_days": None, "q25_days": None, "q75_days": None, "windows": 0}
        x = math.log(level / self.prices[t]) / s
        days = []
        for i in idx:
            base, si = self.lp[i], self.sig[i]
            hit_orig = hit_mirror = None
            for k in range(1, h + 1):
                v = (self.lp[i + k] - base) / si
                if hit_orig is None and ((x < 0 and v <= x) or (x > 0 and v >= x)):
                    hit_orig = k
                if hit_mirror is None and ((x < 0 and -v <= x) or (x > 0 and -v >= x)):
                    hit_mirror = k
                if hit_orig is not None and hit_mirror is not None:
                    break
            days.extend(d for d in (hit_orig, hit_mirror) if d is not None)
        n = 2 * len(idx)
        if not days:
            return {"probability": 0.0, "median_days": None, "q25_days": None, "q75_days": None, "windows": len(idx)}
        days.sort()
        return {"probability": len(days) / n, "q25_days": percentile(days, 0.25), "median_days": percentile(days, 0.5),
                "q75_days": percentile(days, 0.75), "windows": len(idx)}


def enforce_monotonic(events: list[dict[str, Any]], key: str) -> list[str]:
    """Touch probabilities must fall as the level moves away from spot and rise with horizon."""
    notes = []
    for direction in ("below", "above"):
        for h in HORIZONS:
            rows = sorted((e for e in events if e["direction"] == direction and e["horizon_days"] == h and e.get(key) is not None),
                          key=lambda e: abs(e["level_ratio"] - 1.0))
            for i in range(1, len(rows)):
                if rows[i][key] > rows[i - 1][key]:
                    notes.append(f"{key}: {rows[i]['event_key']} capped at {rows[i - 1]['event_key']}")
                    rows[i][key] = rows[i - 1][key]
    shorter = {(e["direction"], e["level_ratio"]): e for e in events if e["horizon_days"] == HORIZONS[0]}
    for e in events:
        if e["horizon_days"] == HORIZONS[-1]:
            s = shorter.get((e["direction"], e["level_ratio"]))
            if s and s.get(key) is not None and e.get(key) is not None and e[key] < s[key]:
                notes.append(f"{key}: {e['event_key']} raised to the {HORIZONS[0]}-day value")
                e[key] = s[key]
    return notes


def forecast_asset(series: Sequence[tuple[date, float]], asset: str, fhs_start: date | None = None,
                   price_source: str = "", min_fhs_windows: int = 120) -> dict[str, Any]:
    """Live forecast at the last observation."""
    if len(series) < 400 and asset == "BTC":
        return {"available": False, "reason": "fewer than 400 daily observations"}
    if len(series) < 150:
        return {"available": False, "reason": "fewer than 150 daily observations"}
    pm = PriceModels(series, fhs_start=fhs_start)
    t = pm.n - 1
    spot = pm.prices[t]
    sigma = pm.blended_sigma(t)
    if sigma is None:
        return {"available": False, "reason": "volatility could not be estimated"}
    as_of = pm.dates[t]
    events, notes = [], []
    fhs_counts = {}
    for h in HORIZONS:
        idx = pm.eligible(t, h)
        fhs_counts[h] = len(idx)
        fhs_ok = len(idx) >= min_fhs_windows
        for ratio in DOWN_LEVELS + UP_LEVELS:
            level = spot * ratio
            p_ln = pm.ln_touch(spot, level, sigma, h)
            p_fhs, _ = pm.fhs_touch(t, h, level, idx) if fhs_ok else (None, len(idx))
            direction = "below" if ratio < 1 else "above"
            events.append({
                "event_key": f"{asset}-{direction}-{round(ratio * 100)}-{h}d",
                "asset": asset, "direction": direction, "level_ratio": ratio, "level": level, "horizon_days": h,
                "definition": (f"{asset} daily close {'at or below' if direction == 'below' else 'at or above'} "
                               f"{level:,.6g} USD on any UTC day from {iso(as_of + timedelta(days=1))} through "
                               f"{iso(as_of + timedelta(days=h))}"),
                "p_ln": p_ln, "p_fhs": p_fhs,
                "reference_probability": pm.climatology_touch(t, h, ratio),
            })
    notes += enforce_monotonic(events, "p_ln")
    notes += enforce_monotonic(events, "p_fhs")
    for e in events:
        parts = [p for p in (e["p_ln"], e["p_fhs"]) if p is not None]
        e["probability"] = sum(parts) / len(parts)
        e["probability_kind"] = "model_ensemble_uncalibrated" if len(parts) == 2 else "model_ln_only_uncalibrated"
    notes += enforce_monotonic(events, "probability")

    ranges = {}
    for h in HORIZONS:
        idx = pm.eligible(t, h)
        ln_q = {q: pm.ln_quantile(spot, sigma, h, q) for q in QUANTILES}
        fhs_q = pm.fhs_quantiles(t, h, QUANTILES, idx) if len(idx) >= min_fhs_windows else None
        ens = {q: math.exp((math.log(ln_q[q]) + math.log(fhs_q[q])) / 2) if fhs_q else ln_q[q] for q in QUANTILES}
        ranges[h] = {"ln": ln_q, "fhs": fhs_q, "ensemble": ens}

    timing = []
    for ratio in (0.8, 1.2):
        level = spot * ratio
        ln_fp = pm.ln_first_passage(spot, level, sigma, 90)
        fhs_fp = pm.fhs_first_passage(t, 90, level) if fhs_counts[90] >= min_fhs_windows else None
        meds = [x["median_days"] for x in (ln_fp, fhs_fp) if x and x.get("median_days") is not None]
        q25s = [x["q25_days"] for x in (ln_fp, fhs_fp) if x and x.get("q25_days") is not None]
        q75s = [x["q75_days"] for x in (ln_fp, fhs_fp) if x and x.get("q75_days") is not None]
        timing.append({
            "event_key": f"{asset}-{'below' if ratio < 1 else 'above'}-{round(ratio * 100)}-90d",
            "direction": "below" if ratio < 1 else "above", "level": level, "level_ratio": ratio, "horizon_days": 90,
            "ln": ln_fp, "fhs": fhs_fp,
            "median_days": round(sum(meds) / len(meds), 1) if meds else None,
            "window_days": [round(min(q25s), 1), round(max(q75s), 1)] if q25s and q75s else None,
            "note": "Days to the first daily close through the level, conditional on it happening within 90 days.",
        })

    bands = []
    q90 = ranges[90]["ensemble"]
    for key, label, lo_q, hi_q, mass, text in SCENARIO_BANDS:
        bands.append({"id": key, "label": label, "horizon_days": 90,
                      "low": q90[lo_q] if lo_q is not None else None, "high": q90[hi_q],
                      "model_mass": mass, "weight_kind": "model-implied mass (uncalibrated; fixed by construction of the bands)",
                      "band_rule": text})

    return {
        "available": True, "asset": asset, "as_of": iso(as_of), "spot": spot, "price_source": price_source,
        "sigma_daily_blended": sigma, "sigma_annualized_blended": sigma * math.sqrt(365.0),
        "sigma_daily_ewma": pm.sig[t], "fhs_windows": fhs_counts,
        "fhs_history_start": iso(pm.dates[pm.fhs_start]) if pm.fhs_start < pm.n else None,
        "events": events, "ranges": {str(h): {k: ({str(q): v for q, v in r.items()} if r else None) for k, r in ranges[h].items()} for h in HORIZONS},
        "timing": timing, "scenarios": bands, "monotonicity_adjustments": notes,
        "models": {
            "FI-LN-1": "Driftless lognormal, blended realized volatility, daily-monitoring barrier correction.",
            "FI-FHS-1": ("Filtered historical simulation on EWMA-scaled windows, mirrored to zero drift. Its history starts in 2011 "
                         "and includes the thin early market, which widens its 90-day tails; see the backtest coverage."),
            "ensemble": "Equal-weight average (probabilities) and geometric average (price quantiles).",
        },
    }


# ---------------------------------------------------------------------------------------------
# Walk-forward backtest: the same two models, re-estimated at each weekly origin with past data only.
# ---------------------------------------------------------------------------------------------

def walk_forward(series: Sequence[tuple[date, float]], start: date = date(2014, 1, 1), step: int = 7,
                 fhs_start: date = date(2011, 1, 1), holdout_start: date = date(2022, 1, 1),
                 min_fhs_windows: int = 200) -> dict[str, Any]:
    if len(series) < 1500:
        return {"available": False, "reason": "fewer than 1,500 daily observations"}
    pm = PriceModels(series, fhs_start=fhs_start)
    first = bisect.bisect_left(pm.dates, start)
    sorted_m = {h: [] for h in HORIZONS}
    sorted_M = {h: [] for h in HORIZONS}
    pool = {h: [] for h in HORIZONS}
    inserted = {h: pm.fhs_start for h in HORIZONS}
    rows: list[dict[str, Any]] = []
    ranges_rows: list[dict[str, Any]] = []
    for h in HORIZONS:
        pm.windows(h)
    t = first
    while t < pm.n:
        sigma = pm.blended_sigma(t)
        s_e = pm.sig[t]
        for h in HORIZONS:
            w = pm.windows(h)
            while inserted[h] + h <= t:
                i = inserted[h]
                if not math.isnan(w["e"][i]):
                    bisect.insort(sorted_m[h], w["m"][i])
                    bisect.insort(sorted_M[h], w["M"][i])
                    bisect.insort(pool[h], w["e"][i])
                    bisect.insort(pool[h], -w["e"][i])
                inserted[h] += 1
            if t + h >= pm.n or sigma is None or s_e is None:
                continue
            n_w = len(sorted_m[h])
            spot = pm.prices[t]
            future = pm.prices[t + 1:t + h + 1]
            fmin, fmax, end = min(future), max(future), pm.prices[t + h]
            segment = "holdout" if pm.dates[t] >= holdout_start else "development"
            if segment == "development" and pm.dates[t + h] >= holdout_start:
                continue  # purge development outcomes crossing the holdout boundary
            for ratio in DOWN_LEVELS + UP_LEVELS:
                level = spot * ratio
                p_ln = pm.ln_touch(spot, level, sigma, h)
                p_fhs = None
                if n_w >= min_fhs_windows:
                    x = math.log(ratio) / s_e
                    if x < 0:
                        hits = bisect.bisect_right(sorted_m[h], x) + (n_w - bisect.bisect_left(sorted_M[h], -x))
                    else:
                        hits = (n_w - bisect.bisect_left(sorted_M[h], x)) + bisect.bisect_right(sorted_m[h], -x)
                    p_fhs = hits / (2 * n_w)
                outcome = (fmin <= level) if ratio < 1 else (fmax >= level)
                rows.append({"origin": pm.dates[t], "h": h, "ratio": ratio, "p_ln": p_ln, "p_fhs": p_fhs,
                             "p_ens": (p_ln + p_fhs) / 2 if p_fhs is not None else None,
                             "outcome": 1 if outcome else 0, "segment": segment,
                             "reference_probability": pm.climatology_touch(t, h, ratio)})
            ln_q = {q: pm.ln_quantile(spot, sigma, h, q) for q in (0.05, 0.25, 0.5, 0.75, 0.95)}
            fhs_q = ({q: spot * math.exp(s_e * percentile(pool[h], q)) for q in ln_q} if n_w >= min_fhs_windows else None)
            ens_q = {q: math.exp((math.log(ln_q[q]) + math.log(fhs_q[q])) / 2) for q in ln_q} if fhs_q else None
            ranges_rows.append({"origin": pm.dates[t], "h": h, "end": end, "segment": segment, "ln": ln_q, "fhs": fhs_q, "ens": ens_q})
        t += step
    return {"available": True, "rows": rows, "ranges": ranges_rows, "first_origin": iso(pm.dates[first]),
            "last_origin": iso(rows[-1]["origin"]) if rows else None, "holdout_start": iso(holdout_start),
            "fhs_history_start": iso(pm.dates[pm.fhs_start])}
