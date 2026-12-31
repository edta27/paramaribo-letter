#!/usr/bin/env python3
"""Verify Forecast Intelligence and editorial ledger hash chains. Read-only.

Checks the canonical JSONL files and the public JSON exports. Does not write
ledgers, catalog.json, or any other repository file.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from editorial_forecast_ledger.ledger import load as load_editorial  # noqa: E402
from forecast_intelligence.common import canonical_json, sha256_hex  # noqa: E402
from forecast_intelligence.ledger import load as load_fi  # noqa: E402

GENESIS = "0" * 64
FI_JSONL = ROOT / "research" / "forecast-intelligence" / "ledger.jsonl"
FI_PUBLIC = ROOT / "public" / "forecast-ledger.json"
ED_JSONL = ROOT / "research" / "editorial-forecast-ledger" / "ledger.jsonl"
ED_PUBLIC = ROOT / "public" / "editorial-forecast-ledger.json"


def record_hash(rec: dict[str, Any]) -> str:
    return sha256_hex(
        canonical_json(
            {
                "seq": rec["seq"],
                "type": rec["type"],
                "recorded_at": rec["recorded_at"],
                "payload": rec["payload"],
                "prev_hash": rec["prev_hash"],
            }
        )
    )


def verify_records(records: list[dict[str, Any]], label: str) -> list[str]:
    errors: list[str] = []
    prev = GENESIS
    for n, rec in enumerate(records, start=1):
        if rec.get("seq") != n:
            errors.append(f"{label}: seq {rec.get('seq')} at position {n}")
        if rec.get("prev_hash") != prev:
            errors.append(f"{label}: record {n} does not chain")
        expected = record_hash(rec)
        if rec.get("hash") != expected:
            errors.append(f"{label}: record {n} hash mismatch")
        prev = rec.get("hash") or prev
    return errors


def verify_public_export(path: Path, jsonl_records: list[dict[str, Any]], label: str) -> list[str]:
    errors: list[str] = []
    data = json.loads(path.read_text(encoding="utf-8"))
    records = data.get("records")
    if not isinstance(records, list):
        return [f"{label}: records is not a list"]
    errors.extend(verify_records(records, label))
    if data.get("entries") != len(records):
        errors.append(f"{label}: entries {data.get('entries')} != {len(records)}")
    head = records[-1]["hash"] if records else None
    if data.get("head_hash") != head:
        errors.append(f"{label}: head_hash does not match last record")
    if [r.get("hash") for r in records] != [r.get("hash") for r in jsonl_records]:
        errors.append(f"{label}: public export hashes differ from canonical JSONL")
    return errors


def _latest_resolutions(records: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    for rec in records:
        if rec.get("type") != "resolution":
            continue
        payload = rec.get("payload") or {}
        fid = payload.get("forecast_id")
        if fid:
            latest[fid] = payload
    return latest


def _is_completed_resolution(payload: dict[str, Any] | None) -> bool:
    """A data_gap row is an attempted resolution, not a completed forecast."""
    return bool(payload) and payload.get("status") != "data_gap"


def fi_counts(records: list[dict[str, Any]]) -> dict[str, int]:
    issued = {
        rec["payload"]["forecast_id"]: rec["payload"]
        for rec in records
        if rec.get("type") in ("issue", "revision") and rec.get("payload", {}).get("forecast_id")
    }
    issued_ids = set(issued)
    latest = _latest_resolutions(records)
    resolved_ids = {fid for fid in issued_ids if _is_completed_resolution(latest.get(fid))}
    btc_issued = sum(1 for payload in issued.values() if payload.get("asset") == "BTC")
    pengu_issued = sum(1 for payload in issued.values() if payload.get("asset") == "PENGU")
    btc_resolved = sum(1 for fid in resolved_ids if issued[fid].get("asset") == "BTC")
    return {
        "records": len(records),
        "issued": len(issued_ids),
        "resolved": len(resolved_ids),
        "open": len(issued_ids - resolved_ids),
        "btc_issued": btc_issued,
        "pengu_issued": pengu_issued,
        "btc_resolved": btc_resolved,
    }


def main() -> int:
    errors: list[str] = []
    fi_records = load_fi(FI_JSONL)
    ed_records = load_editorial(ED_JSONL)
    errors.extend(verify_records(fi_records, "FI JSONL"))
    errors.extend(verify_records(ed_records, "editorial JSONL"))
    errors.extend(verify_public_export(FI_PUBLIC, fi_records, "public/forecast-ledger.json"))
    errors.extend(verify_public_export(ED_PUBLIC, ed_records, "public/editorial-forecast-ledger.json"))

    counts = fi_counts(fi_records)
    print(f"FI JSONL records {counts['records']} breaks {0 if not errors else 'see stderr'}")
    print(
        "FI issued {issued} resolved {resolved} open {open} "
        "BTC issued {btc_issued} resolved {btc_resolved} PENGU issued {pengu_issued}".format(**counts)
    )
    if fi_records:
        print(f"FI head {fi_records[-1]['hash']}")
    print(f"editorial JSONL records {len(ed_records)} issued {sum(1 for r in ed_records if r.get('type') == 'issue')}")
    if ed_records:
        print(f"editorial head {ed_records[-1]['hash']}")

    # Independent re-hash of the public FI export, matching ledger.py.
    public = json.loads(FI_PUBLIC.read_text(encoding="utf-8"))
    digest = hashlib.sha256
    prev = GENESIS
    public_breaks = 0
    for rec in public["records"]:
        payload = canonical_json(
            {
                "seq": rec["seq"],
                "type": rec["type"],
                "recorded_at": rec["recorded_at"],
                "payload": rec["payload"],
                "prev_hash": rec["prev_hash"],
            }
        )
        if rec["prev_hash"] != prev or rec["hash"] != digest(payload.encode("utf-8")).hexdigest():
            public_breaks += 1
        prev = rec["hash"]
    print(f"public forecast-ledger.json records {len(public['records'])} breaks {public_breaks}")

    if errors or public_breaks:
        for item in errors:
            print(item, file=sys.stderr)
        return 1
    print("ledger verification ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
