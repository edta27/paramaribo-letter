"""Paths, timestamps and hashing shared by the editorial forecast ledger.

Canonical JSON and SHA-256 match `scripts/forecast_intelligence/common.py` so the
two ledgers can be verified with the same rule. The files themselves stay separate.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
PUBLIC = ROOT / "public"
RESEARCH = ROOT / "research"
LEDGER_DIR = RESEARCH / "editorial-forecast-ledger"
LEDGER_PATH = LEDGER_DIR / "ledger.jsonl"
LEGACY_PATH = LEDGER_DIR / "legacy-register.json"
HISTORICAL_ISSUE_IDS_PATH = LEDGER_DIR / "historical-issue-ids.json"
PUBLIC_LEDGER_PATH = PUBLIC / "editorial-forecast-ledger.json"
PUBLIC_LEGACY_PATH = PUBLIC / "editorial-forecast-legacy-register.json"
ISSUES_DIR = PUBLIC / "issues"
ISSUE_PAGES_DIR = PUBLIC / "issue-pages"
LEDGER_OPENED_AT = "2026-12-31T12:00:00Z"

GENESIS = "0" * 64
ISO_TS = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z$")


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def iso(value: datetime | date | None) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    return value.isoformat()


def parse_time(value: Any) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, date) and not isinstance(value, datetime):
        return datetime(value.year, value.month, value.day, tzinfo=timezone.utc)
    text = str(value).strip()
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
            day = date.fromisoformat(text)
            return datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def parse_day(value: Any) -> date | None:
    parsed = parse_time(value)
    return parsed.astimezone(timezone.utc).date() if parsed else None


def is_utc_timestamp(value: Any) -> bool:
    return isinstance(value, str) and bool(ISO_TS.fullmatch(value)) and parse_time(value) is not None


def finite(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
