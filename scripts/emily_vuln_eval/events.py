"""Objective stress-event labels. Defined in protocol.py before scoring."""

from __future__ import annotations

import math
from datetime import date, timedelta
from typing import Any

from .data import asof_value
from .protocol import (
    HY_WIDEN_HORIZON_DAYS,
    HY_WIDEN_PP,
    RV_SPIKE_FLOOR_ANN,
    RV_SPIKE_HORIZON_DAYS,
    RV_SPIKE_MULTIPLE,
    RV_TRAIL_DAYS,
)


def index_ohlc(rows: list[dict[str, Any]]) -> dict[date, dict[str, Any]]:
    return {row["date"]: row for row in rows}


def forward_days(origin: date, horizon: int) -> list[date]:
    return [origin + timedelta(days=i) for i in range(1, horizon + 1)]


def max_drawdown_from_close(
    by_date: dict[date, dict[str, Any]],
    origin: date,
    horizon: int,
) -> float | None:
    origin_bar = by_date.get(origin)
    if origin_bar is None:
        return None
    lows = []
    for day in forward_days(origin, horizon):
        bar = by_date.get(day)
        if bar is None:
            return None
        lows.append(bar["low"])
    if not lows:
        return None
    return min(lows) / origin_bar["close"] - 1.0


def realized_vol(closes: list[float]) -> float | None:
    if len(closes) < 3:
        return None
    rets = [math.log(closes[i] / closes[i - 1]) for i in range(1, len(closes))]
    mean = sum(rets) / len(rets)
    var = sum((r - mean) ** 2 for r in rets) / (len(rets) - 1)
    return math.sqrt(var) * math.sqrt(365)


def trailing_closes(by_date: dict[date, dict[str, Any]], origin: date, days: int) -> list[float] | None:
    closes = []
    for i in range(days, -1, -1):
        bar = by_date.get(origin - timedelta(days=i))
        if bar is None:
            return None
        closes.append(bar["close"])
    return closes


def forward_closes(by_date: dict[date, dict[str, Any]], origin: date, days: int) -> list[float] | None:
    origin_bar = by_date.get(origin)
    if origin_bar is None:
        return None
    closes = [origin_bar["close"]]
    for day in forward_days(origin, days):
        bar = by_date.get(day)
        if bar is None:
            return None
        closes.append(bar["close"])
    return closes


def trailing_drawdown(by_date: dict[date, dict[str, Any]], origin: date, days: int) -> float | None:
    bars = []
    for i in range(days, -1, -1):
        bar = by_date.get(origin - timedelta(days=i))
        if bar is None:
            return None
        bars.append(bar)
    peak = bars[0]["close"]
    worst = 0.0
    for bar in bars:
        peak = max(peak, bar["high"])
        worst = min(worst, bar["low"] / peak - 1.0)
    return worst


def label_origin(
    by_date: dict[date, dict[str, Any]],
    hy: list[tuple[date, float]],
    origin: date,
) -> dict[str, Any]:
    out: dict[str, Any] = {"date": origin.isoformat()}
    dd7 = max_drawdown_from_close(by_date, origin, 7)
    dd30 = max_drawdown_from_close(by_date, origin, 30)
    out["btc_dd_7d"] = dd7
    out["btc_dd_30d"] = dd30
    out["btc_dd_7d_20"] = None if dd7 is None else int(dd7 <= -0.20)
    out["btc_dd_30d_20"] = None if dd30 is None else int(dd30 <= -0.20)
    out["btc_dd_30d_30"] = None if dd30 is None else int(dd30 <= -0.30)

    trail = trailing_closes(by_date, origin, RV_TRAIL_DAYS)
    fwd = forward_closes(by_date, origin, RV_SPIKE_HORIZON_DAYS)
    trail_vol = realized_vol(trail) if trail else None
    fwd_vol = realized_vol(fwd) if fwd else None
    out["trail_vol_30d"] = trail_vol
    out["fwd_vol_7d"] = fwd_vol
    if trail_vol is None or fwd_vol is None or trail_vol <= 0:
        out["rv_spike_7d"] = None
    else:
        out["rv_spike_7d"] = int(fwd_vol >= RV_SPIKE_MULTIPLE * trail_vol and fwd_vol >= RV_SPIKE_FLOOR_ANN)

    hy_now = asof_value(hy, origin)
    hy_fwd = asof_value(hy, origin + timedelta(days=HY_WIDEN_HORIZON_DAYS))
    if hy_now is None or hy_fwd is None or hy_fwd[0] <= hy_now[0]:
        out["hy_widen_30d"] = None
        out["hy_change_30d"] = None
    else:
        change = hy_fwd[1] - hy_now[1]
        out["hy_change_30d"] = change
        out["hy_widen_30d"] = int(change >= HY_WIDEN_PP)
    return out
