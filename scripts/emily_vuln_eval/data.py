"""Load dated fixtures and published Emily history. No network access."""

from __future__ import annotations

import csv
import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from tail_risk_eval.data import load_ohlc

from .protocol import FIXTURE_DIR_NAME, LAST_COMPLETE_UTC_DAY

ROOT = Path(__file__).resolve().parents[2]
FIXTURE_ROOT = Path(__file__).resolve().parent / "fixtures" / FIXTURE_DIR_NAME
OHLC_ROOT = ROOT / "scripts" / "tail_risk_eval" / "fixtures" / "2026-12-31"
HISTORY_PATH = ROOT / "public" / "emily-history.json"
LIVE_PATH = ROOT / "public" / "emily-live.js"


def load_manifest(root: Path = FIXTURE_ROOT) -> dict[str, Any]:
    return json.loads((root / "manifest.json").read_text(encoding="utf-8"))


def load_xy_csv(path: Path, last_day: date = LAST_COMPLETE_UTC_DAY) -> list[tuple[date, float]]:
    rows: list[tuple[date, float]] = []
    with path.open(encoding="utf-8") as fh:
        for raw in csv.DictReader(fh):
            day = date.fromisoformat(raw["date"])
            if day > last_day:
                continue
            value_key = "value" if "value" in raw else "supply_usd"
            rows.append((day, float(raw[value_key])))
    rows.sort()
    return rows


def load_fred(series_id: str, root: Path = FIXTURE_ROOT) -> list[tuple[date, float]]:
    return load_xy_csv(root / "fred" / f"{series_id}.csv")


def load_fear_greed(root: Path = FIXTURE_ROOT) -> list[tuple[date, float]]:
    return load_xy_csv(root / "fear-greed.csv")


def load_stablecoins(root: Path = FIXTURE_ROOT) -> list[tuple[date, float]]:
    return load_xy_csv(root / "stablecoins-defillama.csv")


def load_btc_ohlc(venue: str = "coinbase") -> list[dict[str, Any]]:
    name = "btc-usd-coinbase.csv" if venue == "coinbase" else "btc-usd-bitstamp.csv"
    return load_ohlc(OHLC_ROOT / name)


def load_published_history(path: Path = HISTORY_PATH) -> list[dict[str, Any]]:
    rows = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(rows, list):
        raise ValueError("emily-history.json must be a list")
    out = []
    for item in rows:
        if not isinstance(item, dict) or "updated_at" not in item:
            continue
        day = date.fromisoformat(str(item["updated_at"])[:10])
        row = dict(item)
        row["date"] = day
        out.append(row)
    out.sort(key=lambda r: r["date"])
    return out


def asof_value(series: list[tuple[date, float]], day: date) -> tuple[date, float] | None:
    chosen = None
    for stamp, value in series:
        if stamp <= day:
            chosen = (stamp, value)
        else:
            break
    return chosen


def window_asof(
    series: list[tuple[date, float]],
    day: date,
    lookback_days: int,
) -> list[tuple[date, float]]:
    start = day - timedelta(days=lookback_days)
    return [(stamp, value) for stamp, value in series if start <= stamp <= day]


def pct_change(current: float, previous: float) -> float | None:
    if previous == 0:
        return None
    return (current / previous - 1) * 100


def fred_snapshot(
    series: list[tuple[date, float]],
    asof: date,
    lookback_days: int = 45,
) -> dict[str, Any] | None:
    """Reproduce the live FRED snapshot shape using only prints on or before asof."""
    window = window_asof(series, asof, lookback_days)
    if not window:
        last = asof_value(series, asof)
        if last is None:
            return None
        window = [last]
    values = [value for _, value in window]
    previous = values[-6] if len(values) >= 6 else values[0]
    previous_three = values[-4] if len(values) >= 4 else values[0]
    window_high = max(values)
    latest_day, latest = window[-1]
    return {
        "date": latest_day.isoformat(),
        "value": latest,
        "change_3obs_pct": pct_change(latest, previous_three),
        "change_3obs": latest - previous_three,
        "change_5obs_pct": pct_change(latest, previous),
        "change_5obs": latest - previous,
        "window_high": window_high,
        "window_low": min(values),
        "distance_from_window_high_pct": pct_change(latest, window_high),
        "observations": len(window),
    }
