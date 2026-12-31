"""G (ledger). Permanent, append-only, hash-chained forecast ledger.

Each line is one event: an issued forecast, a revision (which issues a new forecast ID and links
back), or a resolution. Nothing is ever edited or removed. A changed or deleted line breaks the
hash chain and the build stops.
"""

from __future__ import annotations

import json
import math
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Sequence

from .common import canonical_json, iso, parse_day, sha256_hex
from .scoring import brier, range_errors, timing_error

GENESIS = "0" * 64
EVENT_TYPES = {"issue", "revision", "resolution", "note"}


class LedgerIntegrityError(RuntimeError):
    pass


def _hash(seq: int, etype: str, recorded_at: str, payload: dict[str, Any], prev_hash: str) -> str:
    return sha256_hex(canonical_json({"seq": seq, "type": etype, "recorded_at": recorded_at,
                                      "payload": payload, "prev_hash": prev_hash}))


def load(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    records = []
    prev = GENESIS
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            raise LedgerIntegrityError(f"line {n} is blank; the ledger never contains blank lines")
        rec = json.loads(line)
        if rec.get("seq") != n:
            raise LedgerIntegrityError(f"line {n} has seq {rec.get('seq')}")
        if rec.get("prev_hash") != prev:
            raise LedgerIntegrityError(f"line {n} does not chain to line {n - 1}")
        expected = _hash(rec["seq"], rec["type"], rec["recorded_at"], rec["payload"], rec["prev_hash"])
        if rec.get("hash") != expected:
            raise LedgerIntegrityError(f"line {n} content does not match its hash")
        records.append(rec)
        prev = rec["hash"]
    return records


def append(path: Path, etype: str, payload: dict[str, Any], recorded_at: datetime) -> dict[str, Any]:
    if etype not in EVENT_TYPES:
        raise ValueError(f"unknown event type {etype}")
    records = load(path)
    seq = len(records) + 1
    prev = records[-1]["hash"] if records else GENESIS
    stamp = iso(recorded_at)
    rec = {"seq": seq, "type": etype, "recorded_at": stamp, "payload": payload, "prev_hash": prev,
           "hash": _hash(seq, etype, stamp, payload, prev)}
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(canonical_json(rec) + "\n")
    return rec


def verify_append_only(old_text: str, new_text: str) -> bool:
    """The new ledger file must start with the old one byte for byte."""
    return new_text.startswith(old_text)


def fold(records: Sequence[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Current state of every forecast. Superseded forecasts stay in the record and stay scored."""
    state: dict[str, dict[str, Any]] = {}
    for rec in records:
        p = rec["payload"]
        if rec["type"] in ("issue", "revision"):
            fid = p["forecast_id"]
            if fid in state:
                raise LedgerIntegrityError(f"forecast id {fid} issued twice")
            state[fid] = {"forecast": p, "issued_seq": rec["seq"], "resolutions": [], "superseded_by": None,
                          "revision_of": p.get("supersedes")}
            if rec["type"] == "revision":
                old = state.get(p.get("supersedes"))
                if old is None:
                    raise LedgerIntegrityError(f"revision {fid} supersedes unknown forecast {p.get('supersedes')}")
                old["superseded_by"] = fid
        elif rec["type"] == "resolution":
            fid = p["forecast_id"]
            if fid not in state:
                raise LedgerIntegrityError(f"resolution for unknown forecast {fid}")
            state[fid]["resolutions"].append({**p, "seq": rec["seq"]})
    for s in state.values():
        s["resolution"] = s["resolutions"][-1] if s["resolutions"] else None
    return state


def revision_chain(state: dict[str, dict[str, Any]], fid: str) -> list[str]:
    chain = [fid]
    cur = state.get(fid)
    while cur and cur.get("revision_of"):
        chain.insert(0, cur["revision_of"])
        cur = state.get(cur["revision_of"])
    cur = state.get(fid)
    while cur and cur.get("superseded_by"):
        chain.append(cur["superseded_by"])
        cur = state.get(cur["superseded_by"])
    return chain


def batch_exists(records: Sequence[dict[str, Any]], batch_id: str) -> bool:
    return any(r["type"] in ("issue", "revision") and r["payload"].get("batch_id") == batch_id for r in records)


def _closes_in_window(prices: Sequence[tuple[date, float]], start: date, end: date) -> list[tuple[date, float]]:
    return [(d, p) for d, p in prices if start <= d <= end]


def resolve_binary(forecast: dict[str, Any], prices: Sequence[tuple[date, float]], max_gap_days: int = 0) -> dict[str, Any] | None:
    """Resolve a daily-close touch event. Returns None while it is still open.

    Uses only closes dated inside [window_start, window_end]; window_start is the first full UTC day
    after issuance, so nothing known at issue time can resolve the forecast.
    """
    ev = forecast["event"]
    start, end = parse_day(ev["window_start"]), parse_day(ev["window_end"])
    level = ev["level"]
    if ev['kind'] not in ('daily_close_at_or_below', 'daily_close_at_or_above'):
        raise ValueError('unsupported binary event kind')
    by_day = {}
    for d, p in _closes_in_window(prices, start, end):
        if not math.isfinite(p) or p <= 0 or (d in by_day and by_day[d] != p):
            return {'outcome': None, 'status': 'data_gap', 'method': 'invalid or conflicting daily close'}
        by_day[d] = p
    closes = sorted(by_day.items())
    for d, p in closes:
        hit = p <= level if ev["kind"] == "daily_close_at_or_below" else p >= level
        if hit:
            return {"outcome": 1, "resolved_on": iso(d), "trigger_close": p, "method": "first qualifying close"}
    if not prices or max(d for d, _ in prices) < end:
        return None
    expected = (end - start).days + 1
    if expected - len(closes) > max_gap_days:
        return {"outcome": None, "status": "data_gap", "missing_days": expected - len(closes),
                "method": "not resolved: too many missing closes in the window"}
    return {"outcome": 0, "resolved_on": iso(end), "method": "window ended without a qualifying close",
            "window_min": min(p for _, p in closes) if closes else None,
            "window_max": max(p for _, p in closes) if closes else None}


def resolve_range(forecast: dict[str, Any], prices: Sequence[tuple[date, float]]) -> dict[str, Any] | None:
    end = parse_day(forecast["price_range"]["horizon_end"])
    close = dict(prices).get(end)
    if close is None:
        if prices and prices[-1][0] > end + timedelta(days=3):
            return {"outcome": None, "status": "data_gap", "method": "horizon-end close missing"}
        return None
    return {"resolved_on": iso(end), "method": "horizon-end close", **range_errors(forecast["price_range"]["quantiles"], close)}


def resolve_timing(forecast: dict[str, Any], prices: Sequence[tuple[date, float]]) -> dict[str, Any] | None:
    ev = forecast["event"]
    res = resolve_binary(forecast, prices)
    if res is None or res.get("outcome") is None:
        return res
    issued = parse_day(forecast["issued_at"])
    actual = (parse_day(res["resolved_on"]) - issued).days if res["outcome"] == 1 else None
    out = {**res, **timing_error(forecast["timing"].get("median_days"), actual), "actual_days": actual}
    window = forecast["timing"].get("window_days")
    if actual is not None and window:
        out["inside_window"] = window[0] <= actual <= window[1]
    out["event_level"] = ev["level"]
    return out


def resolve_open(state: dict[str, dict[str, Any]], prices_by_asset: dict[str, Sequence[tuple[date, float]]]) -> list[dict[str, Any]]:
    """Return resolution payloads for forecasts that can now be resolved (not yet written)."""
    new = []
    for fid, s in state.items():
        if s["resolution"] and s["resolution"].get("status") != "data_gap":
            continue
        f = s["forecast"]
        prices = prices_by_asset.get(f["asset"])
        if not prices:
            continue
        kind = f["forecast_type"]
        res = (resolve_binary(f, prices) if kind == "binary_event" else
               resolve_range(f, prices) if kind == "price_range" else
               resolve_timing(f, prices) if kind == "timing" else None)
        if res is None:
            continue
        if s["resolution"] and s["resolution"].get("status") == "data_gap" and res.get("status") == "data_gap":
            continue
        payload = {"forecast_id": fid, "outcome_source": f.get("event", {}).get("price_source") or f.get("price_source"),
                   "data_as_of": iso(prices[-1][0]), **res}
        if kind == "binary_event" and res.get("outcome") in (0, 1):
            payload["brier"] = brier(f["probability"], res["outcome"])
        new.append(payload)
    return new


def scored_records(state: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Flatten resolved binary forecasts for scoring. Superseded forecasts are included."""
    rows = []
    for fid, s in state.items():
        f, r = s["forecast"], s["resolution"]
        if f["forecast_type"] != "binary_event" or not r or r.get("outcome") not in (0, 1):
            continue
        rows.append({"forecast_id": fid, "asset": f["asset"], "probability": f["probability"], "outcome": r["outcome"],
                     "window_start": f["event"].get("window_start"), "window_end": f["event"].get("window_end"),
                     "horizon_days": f["event"].get("horizon_days"), "regime": f.get("regime_label"),
                     "batch_id": f.get("batch_id"), "reference_probability": f.get("reference_probability"),
                     "superseded": bool(s["superseded_by"])})
    return rows
