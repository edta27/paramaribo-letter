"""Append resolutions for editorial forecasts whose horizon has passed.

Pending forecasts stay pending. Flagged and historical records are never scored.
Price inputs are files; this path does not open a network connection.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .common import LEDGER_PATH, PUBLIC_LEDGER_PATH, parse_time
from .export import export_public
from .ledger import LedgerIntegrityError, append, fold, load, verify_append_only
from .resolve import resolve_open
from .schema import validate_resolution


class ResolveWriteError(RuntimeError):
    pass


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def plan_resolutions(
    *,
    ledger_path: Path = LEDGER_PATH,
    prices_by_product: dict[str, dict[str, Any]],
    now: datetime,
) -> list[dict[str, Any]]:
    records = load(ledger_path)
    state = fold(records)
    planned = []
    for payload in resolve_open(state, prices_by_product, now):
        status = payload.get("status")
        if status == "pending":
            continue
        fid = payload.get("forecast_id")
        forecast = (state.get(fid) or {}).get("forecast")
        if not forecast:
            raise ResolveWriteError(f"resolution planned for unknown forecast {fid}")
        horizon = forecast.get("horizon") if isinstance(forecast.get("horizon"), dict) else {}
        end = parse_time(horizon.get("end"))
        if end is None or now < end:
            continue
        payload = dict(payload)
        payload.setdefault("resolved_at", _iso(now))
        payload.setdefault("counted_as_correct", False)
        problems = validate_resolution(payload, forecast)
        if problems:
            raise ResolveWriteError(f"{fid}: " + "; ".join(problems))
        planned.append(payload)
    return planned


def write_resolutions(
    *,
    ledger_path: Path = LEDGER_PATH,
    public_path: Path = PUBLIC_LEDGER_PATH,
    prices_by_product: dict[str, dict[str, Any]],
    now: datetime,
    dry_run: bool = False,
    export: bool = True,
) -> dict[str, Any]:
    before = ledger_path.read_text(encoding="utf-8") if ledger_path.exists() else ""
    planned = plan_resolutions(ledger_path=ledger_path, prices_by_product=prices_by_product, now=now)
    result = {"dry_run": dry_run, "planned": planned, "written": 0}
    if dry_run or not planned:
        return result
    for payload in planned:
        append(ledger_path, "resolution", payload, now)
    after = ledger_path.read_text(encoding="utf-8")
    if not verify_append_only(before, after):
        raise LedgerIntegrityError("resolution write was not append-only")
    load(ledger_path)
    if export:
        export_public(ledger_path, public_path, generated_at=now)
    result["written"] = len(planned)
    return result
