"""Append-only SHA-256 hash-chained editorial forecast ledger.

Each line is one event: a note, an issued forecast, a correction (a new dated
entry that never edits the original), or a resolution. A changed or deleted line
breaks the chain.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Sequence

from .common import GENESIS, canonical_json, iso, sha256_hex

EVENT_TYPES = {"note", "issue", "correction", "resolution", "flagged"}


class LedgerIntegrityError(RuntimeError):
    pass


def record_hash(seq: int, etype: str, recorded_at: str, payload: dict[str, Any], prev_hash: str) -> str:
    return sha256_hex(canonical_json({
        "seq": seq, "type": etype, "recorded_at": recorded_at,
        "payload": payload, "prev_hash": prev_hash,
    }))


def load(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    records = []
    prev = GENESIS
    text = path.read_text(encoding="utf-8")
    if text == "":
        return []
    for n, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            raise LedgerIntegrityError(f"line {n} is blank; the ledger never contains blank lines")
        rec = json.loads(line)
        if rec.get("seq") != n:
            raise LedgerIntegrityError(f"line {n} has seq {rec.get('seq')}")
        if rec.get("prev_hash") != prev:
            raise LedgerIntegrityError(f"line {n} does not chain to line {n - 1}")
        expected = record_hash(rec["seq"], rec["type"], rec["recorded_at"], rec["payload"], rec["prev_hash"])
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
    rec = {
        "seq": seq, "type": etype, "recorded_at": stamp, "payload": payload,
        "prev_hash": prev, "hash": record_hash(seq, etype, stamp, payload, prev),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(canonical_json(rec) + "\n")
    return rec


def verify_append_only(old_text: str, new_text: str) -> bool:
    """The new ledger file must start with the old one byte for byte."""
    return new_text.startswith(old_text)


def fold(records: Sequence[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Current state of every issued forecast. Originals stay in the chain."""
    state: dict[str, dict[str, Any]] = {}
    for rec in records:
        payload = rec["payload"]
        etype = rec["type"]
        if etype == "note":
            continue
        if etype == "flagged":
            # Flagged records stay in the chain and are never scored as forecasts.
            continue
        if etype == "issue":
            fid = payload["forecast_id"]
            if fid in state:
                raise LedgerIntegrityError(f"forecast id {fid} issued twice")
            state[fid] = {
                "forecast": payload,
                "issued_seq": rec["seq"],
                "issued_recorded_at": rec["recorded_at"],
                "corrections": [],
                "resolutions": [],
            }
        elif etype == "correction":
            fid = payload["forecast_id"]
            if fid not in state:
                raise LedgerIntegrityError(f"correction for unknown forecast {fid}")
            if state[fid]["resolutions"]:
                raise LedgerIntegrityError(f"correction for already resolved forecast {fid}")
            replacement = payload.get("replacement")
            if not isinstance(replacement, dict):
                raise LedgerIntegrityError(f"correction for {fid} is missing a replacement payload")
            if replacement.get("forecast_id") != fid:
                raise LedgerIntegrityError(f"correction for {fid} changes the forecast id")
            state[fid]["corrections"].append({**payload, "seq": rec["seq"], "recorded_at": rec["recorded_at"]})
            state[fid]["forecast"] = replacement
        elif etype == "resolution":
            fid = payload["forecast_id"]
            if fid not in state:
                raise LedgerIntegrityError(f"resolution for unknown forecast {fid}")
            state[fid]["resolutions"].append({**payload, "seq": rec["seq"], "recorded_at": rec["recorded_at"]})
        else:
            raise LedgerIntegrityError(f"unknown event type {etype}")
    for item in state.values():
        item["correction"] = item["corrections"][-1] if item["corrections"] else None
        item["resolution"] = item["resolutions"][-1] if item["resolutions"] else None
    return state


def head_hash(records: Sequence[dict[str, Any]]) -> str:
    return records[-1]["hash"] if records else GENESIS
