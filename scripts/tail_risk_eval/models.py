"""Forecast methods evaluated out of sample. Live issuance code is imported read-only."""

from __future__ import annotations

import math
from typing import Any, Sequence

from forecast_intelligence.forecast import EWMA_LAMBDA, PriceModels

from .protocol import (
    AUDIT_VOL_WINDOW,
    BLEND,
    FHS_MIN_WINDOWS_BTC,
    FHS_MIN_WINDOWS_PENGU,
    FHS_WARMUP,
    HS_WINDOWS,
    MIN_HISTORY_DAYS,
    NAIVE_WORST_WEEKS,
    STUDENT_T_DF_FIXED,
    STUDENT_T_PATHS,
    VOL_SCALE_FLOOR,
    WEEKLY_HORIZON_DAYS,
    WEEKLY_LOW_QUANTILES,
)
from .stats import (
    empirical_quantile,
    gbm_min_quantile,
    gbm_touch_prob,
    log_returns_from_closes,
    sample_stdev,
    zero_price_growth_drift,
)


def _closes(rows: Sequence[dict[str, Any]]) -> list[float]:
    return [r["close"] for r in rows]


def realized_vol(closes: Sequence[float], t: int, window: int) -> float | None:
    if t < window:
        return None
    rets = [math.log(closes[i] / closes[i - 1]) for i in range(t - window + 1, t + 1)]
    return sample_stdev(rets)


def blended_vol(closes: Sequence[float], t: int) -> float | None:
    total_w, acc = 0.0, 0.0
    for window, weight in BLEND:
        sd = realized_vol(closes, t, window)
        if sd is None:
            continue
        acc += weight * sd * sd
        total_w += weight
    if total_w < 0.5:
        return None
    return math.sqrt(acc / total_w)


def ewma_vol_path(closes: Sequence[float], warmup: int = FHS_WARMUP) -> list[float | None]:
    n = len(closes)
    rets = log_returns_from_closes(closes)
    sig: list[float | None] = [None] * n
    if n <= warmup + 1:
        return sig
    var = sum(r * r for r in rets[1:warmup + 1]) / warmup
    sig[warmup] = math.sqrt(var)
    for i in range(warmup + 1, n):
        var = EWMA_LAMBDA * var + (1 - EWMA_LAMBDA) * rets[i] ** 2
        sig[i] = math.sqrt(var)
    return sig


def past_weekly_low_returns(rows: Sequence[dict[str, Any]], t: int, horizon: int = WEEKLY_HORIZON_DAYS,
                            use_lows: bool = True) -> list[float]:
    """Completed weekly-low returns whose window ends on or before origin t."""
    out = []
    last_start = t - horizon
    for i in range(0, last_start + 1):
        window = rows[i + 1:i + horizon + 1]
        if len(window) < horizon or rows[i].get("bad_tick") or any(r.get("bad_tick") for r in window):
            continue
        ref = rows[i]["close"]
        trough = min((r["low"] if use_lows else r["close"]) for r in window)
        out.append(trough / ref - 1.0)
    return out


def hs_quantiles(rows: Sequence[dict[str, Any]], t: int, window_days: int, qs: Sequence[float],
                 use_lows: bool = True) -> dict[float, float] | None:
    start = max(0, t - window_days)
    rets = past_weekly_low_returns(rows[: t + 1], t, use_lows=use_lows)
    # Restrict to windows whose origin is inside the trailing window.
    # past_weekly_low_returns already uses only completed windows ending by t.
    # Recompute with origin restriction:
    rets = []
    horizon = WEEKLY_HORIZON_DAYS
    last_start = t - horizon
    for i in range(start, last_start + 1):
        window = rows[i + 1:i + horizon + 1]
        if len(window) < horizon or rows[i].get("bad_tick") or any(r.get("bad_tick") for r in window):
            continue
        ref = rows[i]["close"]
        trough = min((r["low"] if use_lows else r["close"]) for r in window)
        rets.append(trough / ref - 1.0)
    if len(rets) < max(20, window_days // 4):
        return None
    spot = rows[t]["close"]
    out = {}
    for q in qs:
        rq = empirical_quantile(rets, q)
        if rq is None:
            return None
        out[q] = spot * (1.0 + rq)
    return out


def scaled_hs_quantiles(rows: Sequence[dict[str, Any]], t: int, sig: Sequence[float | None],
                        qs: Sequence[float], use_lows: bool = True) -> dict[float, float] | None:
    horizon = WEEKLY_HORIZON_DAYS
    last_start = t - horizon
    scaled = []
    s_now = sig[t]
    if s_now is None or s_now <= VOL_SCALE_FLOOR:
        return None
    for i in range(0, last_start + 1):
        s_i = sig[i]
        if s_i is None or s_i <= VOL_SCALE_FLOOR:
            continue
        window = rows[i + 1:i + horizon + 1]
        if len(window) < horizon or rows[i].get("bad_tick") or any(r.get("bad_tick") for r in window):
            continue
        ref = rows[i]["close"]
        trough = min((r["low"] if use_lows else r["close"]) for r in window)
        scaled.append(math.log(trough / ref) / s_i)
    if len(scaled) < 40:
        return None
    spot = rows[t]["close"]
    out = {}
    for q in qs:
        z = empirical_quantile(scaled, q)
        if z is None:
            return None
        out[q] = spot * math.exp(s_now * z)
    return out


def gbm_quantiles(spot: float, sigma: float | None, qs: Sequence[float],
                  horizon: int = WEEKLY_HORIZON_DAYS, mu: float = 0.0) -> dict[float, float] | None:
    if sigma is None or sigma <= VOL_SCALE_FLOOR:
        return None
    return {q: gbm_min_quantile(spot, sigma, horizon, q, mu=mu) for q in qs}


def student_t_min_draws(sigma: float, df: float = STUDENT_T_DF_FIXED, horizon: int = WEEKLY_HORIZON_DAYS,
                        paths: int = STUDENT_T_PATHS, seed: int = 0) -> list[float]:
    """Log weekly minima from a unit-variance Student-t random walk."""
    import random
    rng = random.Random(seed)
    scale = math.sqrt(df / (df - 2.0))
    mins = []
    df_int = int(df)
    for _ in range(paths):
        x = 0.0
        m = 0.0
        for _d in range(horizon):
            z = rng.gauss(0.0, 1.0)
            chi = sum(rng.gauss(0.0, 1.0) ** 2 for _k in range(df_int))
            shock = (z / math.sqrt(chi / df)) / scale
            x += sigma * shock
            if x < m:
                m = x
        mins.append(m)
    mins.sort()
    return mins


def student_t_min_quantiles(spot: float, sigma: float | None, qs: Sequence[float],
                            df: float = STUDENT_T_DF_FIXED, horizon: int = WEEKLY_HORIZON_DAYS,
                            paths: int = STUDENT_T_PATHS, seed: int = 0) -> dict[float, float] | None:
    """Monte Carlo weekly minimum of a unit-variance Student-t random walk on closes."""
    if sigma is None or sigma <= VOL_SCALE_FLOOR:
        return None
    mins = student_t_min_draws(sigma, df=df, horizon=horizon, paths=paths, seed=seed)
    n = len(mins)
    out = {}
    for q in qs:
        idx = min(n - 1, max(0, int(q * (n - 1))))
        out[q] = spot * math.exp(mins[idx])
    return out


def naive_worst_low(rows: Sequence[dict[str, Any]], t: int, n_weeks: int, use_lows: bool = True) -> float | None:
    horizon = WEEKLY_HORIZON_DAYS
    drops = []
    # Non-overlapping completed weeks ending on or before t, walking backward.
    end = t
    while len(drops) < n_weeks and end - horizon >= 0:
        start = end - horizon
        window = rows[start + 1:end + 1]
        if len(window) < horizon:
            break
        if rows[start].get("bad_tick") or any(r.get("bad_tick") for r in window):
            end = start
            continue
        ref = rows[start]["close"]
        trough = min((r["low"] if use_lows else r["close"]) for r in window)
        drops.append(trough / ref - 1.0)
        end = start
    if len(drops) < n_weeks:
        return None
    return rows[t]["close"] * (1.0 + min(drops))


def audit_prior_7d_low(rows: Sequence[dict[str, Any]], t: int) -> float | None:
    if t < 6:
        return None
    window = rows[t - 6:t + 1]
    if any(r.get("bad_tick") for r in window):
        return None
    return min(r["low"] for r in window)


def audit_median_12w_decline(rows: Sequence[dict[str, Any]], t: int) -> float | None:
    """Published audit rule: 12 Monday-ended weeks, median low/reference ratio."""
    ratios = []
    # Reconstruct 12 weeks of 7-day windows ending at t, t-7, ...
    end = t
    for _ in range(12):
        start = end - 7
        if start < 2:
            break
        ref_idx = start - 2  # "close two days before that week started" if week starts Wednesday after Monday origin
        # For the generic Monday-origin OOS harness, use the close at the window origin.
        window = rows[start + 1:end + 1]
        if rows[start].get("bad_tick") or any(r.get("bad_tick") for r in window):
            return None
        ref = rows[start]["close"]
        trough = min(r["low"] for r in window)
        ratios.append(trough / ref)
        end = start
    if len(ratios) < 12:
        return None
    ratios.sort()
    median = 0.5 * (ratios[5] + ratios[6])
    return rows[t]["close"] * median


def fhs_min_windows_required(asset: str) -> int:
    return FHS_MIN_WINDOWS_BTC if asset == "BTC" else FHS_MIN_WINDOWS_PENGU


def fi_fhs_low_quantiles(pm: PriceModels, t: int, qs: Sequence[float], asset: str,
                         horizon: int = WEEKLY_HORIZON_DAYS) -> dict[float, float] | None:
    idx = [i for i in range(pm.fhs_start, max(pm.fhs_start, t - horizon + 1))
           if pm.sig[i] is not None and i + horizon < pm.n]
    # Only windows finished by t: i + horizon <= t
    idx = [i for i in idx if i + horizon <= t]
    if len(idx) < fhs_min_windows_required(asset) or pm.sig[t] is None:
        return None
    scaled = []
    for i in idx:
        base, s = pm.lp[i], pm.sig[i]
        lo = hi = 0.0
        for k in range(1, horizon + 1):
            v = (pm.lp[i + k] - base) / s
            if v < lo:
                lo = v
            if v > hi:
                hi = v
        # Live FI-FHS-1 drops up/down asymmetry by pooling each path with its mirror.
        # The mirrored path's minimum is the negative of the original maximum.
        scaled.append(lo)
        scaled.append(-hi)
    spot = pm.prices[t]
    s_now = pm.sig[t]
    out = {}
    for q in qs:
        z = empirical_quantile(scaled, q)
        if z is None:
            return None
        out[q] = spot * math.exp(s_now * z)
    return out


def ensemble_quantiles(a: dict[float, float] | None, b: dict[float, float] | None,
                       qs: Sequence[float]) -> dict[float, float] | None:
    if a and b:
        return {q: math.exp((math.log(a[q]) + math.log(b[q])) / 2.0) for q in qs}
    return a or b


def forecast_origin(rows: Sequence[dict[str, Any]], t: int, asset: str, pm: PriceModels | None,
                    sig_ewma: Sequence[float | None], use_lows: bool = True) -> dict[str, Any]:
    """All method forecasts at origin index t, using rows[:t+1] only."""
    spot = rows[t]["close"]
    closes = _closes(rows[: t + 1])
    qs = WEEKLY_LOW_QUANTILES
    sigma90 = realized_vol(closes, t, AUDIT_VOL_WINDOW)
    sigma_blend = blended_vol(closes, t)
    methods: dict[str, Any] = {}

    audit_mu = None if sigma90 is None else zero_price_growth_drift(sigma90)
    methods["audit_gbm90"] = {
        "quantiles": None if audit_mu is None else gbm_quantiles(spot, sigma90, qs, mu=audit_mu),
        "point": None if sigma90 is None else gbm_min_quantile(spot, sigma90, WEEKLY_HORIZON_DAYS, 0.50, mu=audit_mu),
        "sigma": sigma90,
        "p_drop_20": None if sigma90 is None else gbm_touch_prob(spot, spot * 0.8, sigma90, WEEKLY_HORIZON_DAYS, mu=audit_mu),
    }
    methods["audit_prior_7d_low"] = {"point": audit_prior_7d_low(rows, t), "quantiles": None, "p_drop_20": None}
    methods["audit_median_12w_decline"] = {"point": audit_median_12w_decline(rows, t), "quantiles": None, "p_drop_20": None}

    ln_q = gbm_quantiles(spot, sigma_blend, qs)
    methods["fi_ln_blend"] = {
        "quantiles": ln_q,
        "point": None if not ln_q else ln_q[0.50],
        "sigma": sigma_blend,
        "p_drop_20": None if sigma_blend is None else gbm_touch_prob(spot, spot * 0.8, sigma_blend, WEEKLY_HORIZON_DAYS),
    }

    fhs_q = fi_fhs_low_quantiles(pm, t, qs, asset) if pm is not None else None
    p_fhs_20 = None
    if fhs_q is not None:
        # Empirical P(weekly low / spot - 1 <= -0.20) from the same scaled minima.
        horizon = WEEKLY_HORIZON_DAYS
        idx = [i for i in range(pm.fhs_start, max(pm.fhs_start, t - horizon + 1)) if pm.sig[i] and i + horizon <= t]
        hits = 0
        x = math.log(0.8) / pm.sig[t]
        for i in idx:
            base, s = pm.lp[i], pm.sig[i]
            lo = hi = 0.0
            for k in range(1, horizon + 1):
                v = (pm.lp[i + k] - base) / s
                if v < lo:
                    lo = v
                if v > hi:
                    hi = v
            if lo <= x:
                hits += 1
            if hi >= -x:
                hits += 1
        p_fhs_20 = hits / (2 * len(idx)) if idx else None
    methods["fi_fhs"] = {
        "quantiles": fhs_q,
        "point": None if not fhs_q else fhs_q[0.50],
        "sigma": None if pm is None else pm.sig[t],
        "p_drop_20": p_fhs_20,
    }
    ens_q = ensemble_quantiles(ln_q, fhs_q, qs)
    p_ens = None
    parts = [p for p in (methods["fi_ln_blend"]["p_drop_20"], p_fhs_20) if p is not None]
    if parts:
        p_ens = sum(parts) / len(parts)
    methods["fi_ensemble"] = {
        "quantiles": ens_q,
        "point": None if not ens_q else ens_q[0.50],
        "sigma": sigma_blend,
        "p_drop_20": p_ens,
    }

    for window in HS_WINDOWS:
        hq = hs_quantiles(rows, t, window, qs, use_lows=use_lows)
        p20 = None
        if hq is not None:
            # Historical frequency of 20% weekly-low drops in the same trailing window.
            start = max(0, t - window)
            drops = []
            last_start = t - WEEKLY_HORIZON_DAYS
            for i in range(start, last_start + 1):
                w = rows[i + 1:i + WEEKLY_HORIZON_DAYS + 1]
                if len(w) < WEEKLY_HORIZON_DAYS or rows[i].get("bad_tick") or any(r.get("bad_tick") for r in w):
                    continue
                trough = min((r["low"] if use_lows else r["close"]) for r in w)
                drops.append(trough / rows[i]["close"] - 1.0)
            if drops:
                p20 = sum(1 for d in drops if d <= -0.20) / len(drops)
        methods[f"hs_{window}"] = {
            "quantiles": hq,
            "point": None if not hq else hq[0.50],
            "p_drop_20": p20,
        }

    ewma_q = gbm_quantiles(spot, sig_ewma[t], qs)
    methods["ewma_normal"] = {
        "quantiles": ewma_q,
        "point": None if not ewma_q else ewma_q[0.50],
        "sigma": sig_ewma[t],
        "p_drop_20": None if sig_ewma[t] is None else gbm_touch_prob(spot, spot * 0.8, sig_ewma[t], WEEKLY_HORIZON_DAYS),
    }
    seed = rows[t]["date"].toordinal() + (0 if asset == "BTC" else 17)
    sigma_t = sigma_blend if sigma_blend else sigma90
    t_q = None
    p_t_20 = None
    if sigma_t is not None and sigma_t > VOL_SCALE_FLOOR:
        draws = student_t_min_draws(sigma_t, seed=seed)
        n = len(draws)
        t_q = {q: spot * math.exp(draws[min(n - 1, max(0, int(q * (n - 1))))]) for q in qs}
        thresh = math.log(0.8)
        p_t_20 = sum(1 for m in draws if m <= thresh) / n
    methods["student_t_df5"] = {
        "quantiles": t_q,
        "point": None if not t_q else t_q[0.50],
        "p_drop_20": p_t_20,
    }

    for n_weeks in NAIVE_WORST_WEEKS:
        point = naive_worst_low(rows, t, n_weeks, use_lows=use_lows)
        methods[f"naive_worst_{n_weeks}w"] = {"quantiles": None, "point": point, "p_drop_20": None}

    if t < MIN_HISTORY_DAYS:
        for name in list(methods):
            methods[name] = {"quantiles": None, "point": None, "p_drop_20": None, "unavailable": "warmup"}
    return {"spot": spot, "methods": methods, "sigma90": sigma90, "sigma_blend": sigma_blend, "sigma_ewma": sig_ewma[t]}


