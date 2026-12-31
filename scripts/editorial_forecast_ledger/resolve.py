"""Resolve due editorial forecasts from recorded daily prices.

A forecast stays pending until its horizon has ended and the required completed
closes are present. Missing prices produce data_gap, not a guessed outcome.
Legacy and otherwise unscorable records are never resolved here.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

from .common import parse_day, parse_time
from .prices import closes_by_day
from .scoring import score_forecast


def _days_in_horizon(start: datetime, end: datetime) -> list[date]:
    first = start.astimezone(timezone.utc).date()
    last = end.astimezone(timezone.utc).date()
    days = []
    cur = first
    while cur <= last:
        days.append(cur)
        cur += timedelta(days=1)
    return days


def _value_for(bar: dict[str, float], ref: str) -> float | None:
    if ref == "completed_utc_daily_close":
        return bar.get("close")
    if ref == "utc_daily_high" or ref == "intraday_touch":
        return bar.get("high")
    if ref == "utc_daily_low":
        return bar.get("low")
    return None


def _compare(value: float, comparison: str, threshold: float) -> bool:
    if comparison == "gt":
        return value > threshold
    if comparison == "gte":
        return value >= threshold
    if comparison == "lt":
        return value < threshold
    if comparison == "lte":
        return value <= threshold
    if comparison == "eq":
        return value == threshold
    raise ValueError(f"unsupported comparison {comparison}")


def event_holds(event: dict[str, Any], bars: dict[date, dict[str, float]], days: list[date]) -> bool | None:
    """Return True/False, or None if a required bar is missing."""
    if "all_of" in event:
        results = [event_holds(clause, bars, days) for clause in event["all_of"]]
        if any(r is None for r in results):
            return None
        return all(results)
    if "any_of" in event:
        results = [event_holds(clause, bars, days) for clause in event["any_of"]]
        if any(r is True for r in results):
            return True
        if any(r is None for r in results):
            return None
        return False

    ref = event["reference_price_type"]
    window = event["window"]
    comparison = event["comparison"]
    threshold = float(event["threshold"])

    def series() -> list[tuple[date, float]] | None:
        out = []
        for day in days:
            bar = bars.get(day)
            if bar is None:
                return None
            value = _value_for(bar, ref)
            if value is None:
                return None
            out.append((day, value))
        return out

    values = series()
    if values is None:
        return None
    if window in {"any_in_horizon", "first_qualifying"}:
        return any(_compare(v, comparison, threshold) for _, v in values)
    if window == "all_in_horizon":
        return all(_compare(v, comparison, threshold) for _, v in values)
    if window == "horizon_end":
        return _compare(values[-1][1], comparison, threshold)
    raise ValueError(f"unsupported window {window}")


def first_trigger(event: dict[str, Any], bars: dict[date, dict[str, float]], days: list[date]) -> dict[str, Any] | None:
    if "all_of" in event or "any_of" in event:
        return None
    if event.get("window") not in {"any_in_horizon", "first_qualifying"}:
        return None
    ref = event["reference_price_type"]
    for day in days:
        bar = bars.get(day)
        if not bar:
            return None
        value = _value_for(bar, ref)
        if value is None:
            return None
        if _compare(value, event["comparison"], float(event["threshold"])):
            return {"date": day.isoformat(), "value": value, "reference_price_type": ref}
    return None


def resolve_forecast(forecast: dict[str, Any], price_data: dict[str, Any], now: datetime,
                     history: list[str] | None = None) -> dict[str, Any]:
    """Resolve one forecast. Does not write the ledger."""
    fid = forecast["forecast_id"]
    horizon = forecast.get("horizon") if isinstance(forecast.get("horizon"), dict) else {}
    end = parse_time(horizon.get("end"))
    start = parse_time(horizon.get("start"))
    if end is None or start is None:
        return {"forecast_id": fid, "status": "unscorable", "reason": "missing fixed horizon",
                "counted_as_correct": False}
    if now < end:
        return {"forecast_id": fid, "status": "pending", "reason": "horizon has not ended",
                "counted_as_correct": False}

    bars = closes_by_day(price_data)
    days = _days_in_horizon(start, end)
    missing = [d.isoformat() for d in days if d not in bars]
    if missing:
        last_available = max(bars) if bars else None
        if last_available is None or last_available < days[-1]:
            # Still waiting for the horizon-end close to exist in the file.
            if last_available is None or last_available < days[-1]:
                if not bars or max(bars) < days[-1]:
                    return {"forecast_id": fid, "status": "pending",
                            "reason": "horizon-end close is not yet in the price file",
                            "counted_as_correct": False}
        return {"forecast_id": fid, "status": "data_gap", "missing_days": missing,
                "reason": "one or more horizon days are missing from the price file",
                "counted_as_correct": False}

    held = []
    evidence_rows = []
    for outcome in forecast["outcomes"]:
        result = event_holds(outcome["event"], bars, days)
        if result is None:
            return {"forecast_id": fid, "status": "data_gap",
                    "reason": f"event for {outcome['outcome_id']} could not be evaluated",
                    "counted_as_correct": False}
        trigger = first_trigger(outcome["event"], bars, days) if result else None
        evidence_rows.append({
            "outcome_id": outcome["outcome_id"],
            "held": result,
            "first_trigger": trigger,
        })
        if result:
            held.append(outcome["outcome_id"])

    exclusive = bool(forecast.get("mutually_exclusive"))
    exhaustive = bool(forecast.get("exhaustive"))
    if exclusive and len(held) > 1:
        return {"forecast_id": fid, "status": "unscorable",
                "reason": "more than one mutually exclusive outcome held",
                "evidence": {"outcomes": evidence_rows},
                "counted_as_correct": False}
    if exhaustive and len(held) == 0:
        return {"forecast_id": fid, "status": "unscorable",
                "reason": "no exhaustive outcome held",
                "evidence": {"outcomes": evidence_rows},
                "counted_as_correct": False}
    if len(held) != 1:
        return {"forecast_id": fid, "status": "unscorable",
                "reason": "resolution did not identify exactly one outcome",
                "evidence": {"outcomes": evidence_rows},
                "counted_as_correct": False}

    realized = held[0]
    scores = score_forecast(forecast, realized, history=history)
    return {
        "forecast_id": fid,
        "status": "resolved",
        "outcome_id": realized,
        "resolved_at": end.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "evidence": {
            "data_source": forecast["resolution"]["data_source"],
            "price_source": price_data.get("source"),
            "product": price_data.get("product"),
            "horizon_start": horizon["start"],
            "horizon_end": horizon["end"],
            "closes_used": [{"date": d.isoformat(), **bars[d]} for d in days],
            "outcomes": evidence_rows,
        },
        "scores": scores,
        "counted_as_correct": False,
    }


def resolve_open(state: dict[str, dict[str, Any]], prices_by_product: dict[str, dict[str, Any]],
                 now: datetime) -> list[dict[str, Any]]:
    """Return resolution payloads for forecasts that can now be classified."""
    history_by_kind: dict[str, list[str]] = {}
    for item in state.values():
        res = item.get("resolution")
        if res and res.get("status") == "resolved" and res.get("outcome_id"):
            key = item["forecast"]["forecast_kind"] + ":" + ",".join(
                o["outcome_id"] for o in item["forecast"]["outcomes"]
            )
            history_by_kind.setdefault(key, []).append(res["outcome_id"])

    out = []
    for fid, item in state.items():
        existing = item.get("resolution")
        if existing and existing.get("status") in {"resolved", "unscorable"}:
            continue
        forecast = item["forecast"]
        product = None
        for outcome in forecast.get("outcomes") or []:
            event = outcome.get("event") or {}
            product = event.get("product") or (event.get("all_of") or [{}])[0].get("product")
            if product:
                break
        price_data = prices_by_product.get(product) or prices_by_product.get(forecast.get("asset"))
        if not price_data:
            out.append({"forecast_id": fid, "status": "pending",
                        "reason": "no price file for this asset", "counted_as_correct": False})
            continue
        key = forecast["forecast_kind"] + ":" + ",".join(o["outcome_id"] for o in forecast["outcomes"])
        payload = resolve_forecast(forecast, price_data, now, history=history_by_kind.get(key))
        if existing and existing.get("status") == payload.get("status") == "pending":
            continue
        if existing and existing.get("status") == "data_gap" and payload.get("status") == "data_gap":
            continue
        out.append(payload)
    return out
