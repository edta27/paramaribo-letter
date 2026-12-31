"""Price fixtures and optional public OHLC fetchers.

Tests pass recorded candles and never open a network connection. The live path
uses free public Coinbase Exchange or Bitstamp OHLC only. This pull request does
not run the live path against production.
"""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .common import parse_day

USER_AGENT = "Paramaribo-Letter-EditorialForecastLedger/1.0 (+https://www.paramariboletter.com)"


def load_price_file(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if "closes" not in data:
        raise ValueError("price file must contain a closes array")
    return data


def closes_by_day(price_data: dict[str, Any]) -> dict[date, dict[str, float]]:
    out: dict[date, dict[str, float]] = {}
    for row in price_data.get("closes") or []:
        day = parse_day(row.get("date") or row.get("day"))
        if day is None:
            continue
        close = row.get("close")
        if close is None:
            continue
        item = {"close": float(close)}
        if row.get("high") is not None:
            item["high"] = float(row["high"])
        if row.get("low") is not None:
            item["low"] = float(row["low"])
        if day in out and out[day] != item:
            raise ValueError(f"conflicting prices for {day.isoformat()}")
        out[day] = item
    return out


def _http_json(url: str) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_coinbase_daily(product: str, start: date, end: date) -> dict[str, Any]:
    """Coinbase Exchange public candles. granularity 86400 is a UTC day.

    Each row is [time, low, high, open, close, volume]. The current UTC day is
    omitted because that candle is not a completed close.
    """
    start_ts = datetime(start.year, start.month, start.day, tzinfo=timezone.utc)
    end_ts = datetime(end.year, end.month, end.day, tzinfo=timezone.utc) + timedelta(days=1)
    query = urllib.parse.urlencode({
        "granularity": 86400,
        "start": start_ts.isoformat().replace("+00:00", "Z"),
        "end": end_ts.isoformat().replace("+00:00", "Z"),
    })
    url = f"https://api.exchange.coinbase.com/products/{product}/candles?{query}"
    rows = _http_json(url)
    today = datetime.now(timezone.utc).date()
    closes = []
    for row in rows:
        day = datetime.fromtimestamp(int(row[0]), tz=timezone.utc).date()
        if day >= today:
            continue
        if start <= day <= end:
            closes.append({"date": day.isoformat(), "low": float(row[1]), "high": float(row[2]),
                           "close": float(row[4])})
    closes.sort(key=lambda r: r["date"])
    return {
        "source": "coinbase",
        "product": product,
        "reference_price_type": "completed_utc_daily_close",
        "url": url,
        "closes": closes,
    }


def fetch_bitstamp_daily(product: str, start: date, end: date) -> dict[str, Any]:
    pair = product.replace("-", "").lower()
    start_ts = int(datetime(start.year, start.month, start.day, tzinfo=timezone.utc).timestamp())
    url = f"https://www.bitstamp.net/api/v2/ohlc/{pair}/?step=86400&limit=1000&start={start_ts}"
    payload = _http_json(url)
    today = datetime.now(timezone.utc).date()
    closes = []
    for row in payload.get("data", {}).get("ohlc") or []:
        day = datetime.fromtimestamp(int(row["timestamp"]), tz=timezone.utc).date()
        if day >= today:
            continue
        if start <= day <= end:
            closes.append({"date": day.isoformat(), "low": float(row["low"]), "high": float(row["high"]),
                           "close": float(row["close"])})
    closes.sort(key=lambda r: r["date"])
    return {
        "source": "bitstamp",
        "product": product,
        "reference_price_type": "completed_utc_daily_close",
        "url": url,
        "closes": closes,
    }
