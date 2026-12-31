"""Load dated OHLC fixtures. No network access."""

from __future__ import annotations

import csv
import json
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from .protocol import BAD_TICK_LOW_FRACTION, FIXTURE_DIR_NAME, LAST_COMPLETE_UTC_DAY

FIXTURE_ROOT = Path(__file__).resolve().parent / "fixtures" / FIXTURE_DIR_NAME


def load_manifest(root: Path = FIXTURE_ROOT) -> dict[str, Any]:
    return json.loads((root / "manifest.json").read_text(encoding="utf-8"))


def load_ohlc(path: Path, last_day: date = LAST_COMPLETE_UTC_DAY) -> list[dict[str, Any]]:
    rows = []
    with path.open(encoding="utf-8") as fh:
        for raw in csv.DictReader(fh):
            day = date.fromisoformat(raw["date"])
            if day > last_day:
                continue
            row = {
                "date": day,
                "open": float(raw["open"]),
                "high": float(raw["high"]),
                "low": float(raw["low"]),
                "close": float(raw["close"]),
                "volume": float(raw["volume"]) if raw.get("volume") not in (None, "") else None,
            }
            if min(row["open"], row["high"], row["low"], row["close"]) <= 0:
                raise ValueError(f"non-positive OHLC on {day} in {path}")
            if row["low"] > min(row["open"], row["close"], row["high"]) or row["high"] < max(row["open"], row["close"], row["low"]):
                raise ValueError(f"inconsistent OHLC on {day} in {path}")
            body_low = min(row["open"], row["close"])
            row["bad_tick"] = row["low"] < BAD_TICK_LOW_FRACTION * body_low
            rows.append(row)
    rows.sort(key=lambda r: r["date"])
    return rows


def load_primary_series(root: Path = FIXTURE_ROOT) -> dict[str, list[dict[str, Any]]]:
    return {
        "BTC": load_ohlc(root / "btc-usd-coinbase.csv"),
        "PENGU": load_ohlc(root / "pengu-usd-coinbase.csv"),
    }


def closes(rows: list[dict[str, Any]]) -> list[tuple[date, float]]:
    return [(r["date"], r["close"]) for r in rows]


def index_by_date(rows: list[dict[str, Any]]) -> dict[date, dict[str, Any]]:
    return {r["date"]: r for r in rows}


def utc_today() -> date:
    return datetime.now(timezone.utc).date()
