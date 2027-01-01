"""Public JSON export of the editorial ledger. Not a sitewide research API."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from . import LEDGER_VERSION
from .common import LEDGER_PATH, PUBLIC_LEDGER_PATH, iso, utcnow, write_json
from .ledger import fold, head_hash, load
from .scoring import summarize


def export_public(ledger_path: Path = LEDGER_PATH, dest: Path = PUBLIC_LEDGER_PATH,
                  generated_at: datetime | None = None) -> dict[str, Any]:
    records = load(ledger_path)
    state = fold(records)
    rows = []
    for fid, item in state.items():
        resolution = item.get("resolution") or {"status": "pending", "counted_as_correct": False}
        rows.append({
            "forecast_id": fid,
            "status": resolution.get("status") or "pending",
            "scores": resolution.get("scores"),
        })
    for rec in records:
        if rec.get("type") != "flagged":
            continue
        rows.append({
            "forecast_id": rec["payload"].get("forecast_id"),
            "status": "unscorable",
            "scores": None,
        })
    payload = {
        "license": "CC-BY-4.0",
        "ledger": "editorial-forecast-ledger",
        "ledger_version": LEDGER_VERSION,
        "separate_from": "public/forecast-ledger.json",
        "generated_at": iso(generated_at or utcnow()),
        "entries": len(records),
        "head_hash": head_hash(records),
        "hash_rule": "SHA-256 of canonical JSON {seq,type,recorded_at,payload,prev_hash}; genesis prev_hash is 64 zeros",
        "issued_forecasts": len(state),
        "score_summary": summarize(rows),
        "records": records,
    }
    write_json(dest, payload)
    return payload
