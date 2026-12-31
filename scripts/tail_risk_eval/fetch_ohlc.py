#!/usr/bin/env python3
"""Fetch free public daily OHLC and write dated fixtures.

Tests never call this script. Re-running it needs network access. Failed venues
are recorded in the manifest; values are never invented.
"""

from __future__ import annotations

import argparse
import csv
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from .protocol import (
    BTC_PRODUCT,
    FIXTURE_DIR_NAME,
    LAST_COMPLETE_UTC_DAY,
    OHLC_GRANULARITY_SECONDS,
    PENGU_PRODUCT,
    PRIMARY_VENUE,
)

ROOT = Path(__file__).resolve().parents[2]
FIXTURE_ROOT = Path(__file__).resolve().parent / "fixtures" / FIXTURE_DIR_NAME
USER_AGENT = "Paramaribo-Letter-TailRiskEval/1.0 (+https://www.paramariboletter.com)"
COINBASE_URL = "https://api.exchange.coinbase.com/products/{product}/candles"
OKX_URL = "https://www.okx.com/api/v5/market/history-candles"
BITSTAMP_URL = "https://www.bitstamp.net/api/v2/ohlc/btcusd/"


def http_get(url: str, timeout: int = 45) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _get_with_retry(url: str, attempts: int = 4) -> bytes:
    last: Exception | None = None
    for n in range(attempts):
        try:
            return http_get(url)
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            last = exc
            time.sleep(min(8, 2 ** n))
    raise RuntimeError(f"{type(last).__name__}: {last}")


def parse_coinbase_candles(payload: list) -> list[dict]:
    rows = []
    for item in payload:
        if not isinstance(item, list) or len(item) < 5:
            continue
        ts, low, high, open_, close = item[:5]
        volume = item[5] if len(item) > 5 else None
        day = datetime.fromtimestamp(int(ts), tz=timezone.utc).date()
        rows.append({
            "date": day,
            "open": float(open_),
            "high": float(high),
            "low": float(low),
            "close": float(close),
            "volume": None if volume is None else float(volume),
        })
    return rows


def fetch_coinbase(product: str, start: date, end: date) -> list[dict]:
    """Coinbase returns at most 300 daily candles per request, newest first."""
    by_day: dict[date, dict] = {}
    cursor_end = end + timedelta(days=1)
    while cursor_end > start:
        cursor_start = max(start, cursor_end - timedelta(days=299))
        query = urllib.parse.urlencode({
            "granularity": OHLC_GRANULARITY_SECONDS,
            "start": datetime(cursor_start.year, cursor_start.month, cursor_start.day, tzinfo=timezone.utc).isoformat().replace("+00:00", "Z"),
            "end": datetime(cursor_end.year, cursor_end.month, cursor_end.day, tzinfo=timezone.utc).isoformat().replace("+00:00", "Z"),
        })
        url = COINBASE_URL.format(product=product) + "?" + query
        payload = json.loads(_get_with_retry(url).decode("utf-8"))
        if not isinstance(payload, list):
            raise RuntimeError(f"unexpected Coinbase payload for {product}: {payload!r}"[:300])
        for row in parse_coinbase_candles(payload):
            if start <= row["date"] <= end:
                by_day[row["date"]] = row
        cursor_end = cursor_start
        time.sleep(0.35)
    return [by_day[d] for d in sorted(by_day)]


def parse_okx_candles(payload: dict) -> list[dict]:
    rows = []
    for item in payload.get("data") or []:
        ts, open_, high, low, close = item[:5]
        volume = item[5] if len(item) > 5 else None
        day = datetime.fromtimestamp(int(ts) / 1000, tz=timezone.utc).date()
        rows.append({
            "date": day,
            "open": float(open_),
            "high": float(high),
            "low": float(low),
            "close": float(close),
            "volume": None if volume is None else float(volume),
        })
    return rows


def fetch_okx(inst_id: str, start: date, end: date) -> list[dict]:
    by_day: dict[date, dict] = {}
    after = None
    for _ in range(400):
        params = {"instId": inst_id, "bar": "1Dutc", "limit": "100"}
        if after is not None:
            params["after"] = str(after)
        url = OKX_URL + "?" + urllib.parse.urlencode(params)
        payload = json.loads(_get_with_retry(url).decode("utf-8"))
        if payload.get("code") not in ("0", 0, None):
            raise RuntimeError(f"OKX error for {inst_id}: {payload}")
        batch = parse_okx_candles(payload)
        if not batch:
            break
        oldest = min(r["date"] for r in batch)
        for row in batch:
            if start <= row["date"] <= end:
                by_day[row["date"]] = row
        after = int(datetime(oldest.year, oldest.month, oldest.day, tzinfo=timezone.utc).timestamp() * 1000)
        if oldest <= start:
            break
        time.sleep(0.25)
    return [by_day[d] for d in sorted(by_day)]


def fetch_bitstamp_btc(start: date, end: date) -> list[dict]:
    by_day: dict[date, dict] = {}
    cursor = start
    while cursor <= end:
        params = urllib.parse.urlencode({
            "step": 86400,
            "limit": 1000,
            "start": int(datetime(cursor.year, cursor.month, cursor.day, tzinfo=timezone.utc).timestamp()),
        })
        payload = json.loads(_get_with_retry(BITSTAMP_URL + "?" + params).decode("utf-8"))
        ohlc = ((payload.get("data") or {}).get("ohlc")) or []
        if not ohlc:
            break
        last_day = None
        for item in ohlc:
            day = datetime.fromtimestamp(int(item["timestamp"]), tz=timezone.utc).date()
            last_day = day
            if start <= day <= end:
                by_day[day] = {
                    "date": day,
                    "open": float(item["open"]),
                    "high": float(item["high"]),
                    "low": float(item["low"]),
                    "close": float(item["close"]),
                    "volume": float(item["volume"]) if item.get("volume") not in (None, "") else None,
                }
        if last_day is None or last_day >= end:
            break
        cursor = last_day + timedelta(days=1)
        time.sleep(0.25)
    return [by_day[d] for d in sorted(by_day)]


def write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=["date", "open", "high", "low", "close", "volume"])
        writer.writeheader()
        for row in rows:
            writer.writerow({
                "date": row["date"].isoformat(),
                "open": f"{row['open']:.10g}",
                "high": f"{row['high']:.10g}",
                "low": f"{row['low']:.10g}",
                "close": f"{row['close']:.10g}",
                "volume": "" if row.get("volume") is None else f"{row['volume']:.10g}",
            })


def series_summary(rows: list[dict]) -> dict:
    if not rows:
        return {"rows": 0, "first": None, "last": None, "missing_days": None}
    first, last = rows[0]["date"], rows[-1]["date"]
    have = {r["date"] for r in rows}
    missing = 0
    day = first
    while day <= last:
        if day not in have:
            missing += 1
        day += timedelta(days=1)
    bad = [r["date"].isoformat() for r in rows if not (r["low"] <= r["high"] and r["low"] <= r["close"] <= r["high"] and r["low"] <= r["open"] <= r["high"])]
    return {
        "rows": len(rows),
        "first": first.isoformat(),
        "last": last.isoformat(),
        "missing_days": missing,
        "ohlc_inconsistencies": bad[:20],
        "ohlc_inconsistency_count": len(bad),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--end", default=LAST_COMPLETE_UTC_DAY.isoformat())
    parser.add_argument("--out", default=str(FIXTURE_ROOT))
    args = parser.parse_args()
    end = date.fromisoformat(args.end)
    out = Path(args.out)
    retrieved_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    manifest = {
        "fixture_date": FIXTURE_DIR_NAME,
        "retrieved_at": retrieved_at,
        "last_complete_utc_day": end.isoformat(),
        "primary_venue": PRIMARY_VENUE,
        "note": "Free public OHLC. Incomplete current UTC day excluded. Tests read these files and do not fetch.",
        "series": {},
        "failures": [],
    }

    jobs = [
        ("coinbase", "BTC-USD", lambda: fetch_coinbase(BTC_PRODUCT, date(2015, 1, 1), end), "btc-usd-coinbase.csv"),
        ("coinbase", "PENGU-USD", lambda: fetch_coinbase(PENGU_PRODUCT, date(2024, 12, 1), end), "pengu-usd-coinbase.csv"),
        ("okx", "BTC-USDT", lambda: fetch_okx("BTC-USDT", date(2018, 1, 1), end), "btc-usdt-okx.csv"),
        ("okx", "PENGU-USDT", lambda: fetch_okx("PENGU-USDT", date(2024, 12, 1), end), "pengu-usdt-okx.csv"),
        ("bitstamp", "BTC-USD", lambda: fetch_bitstamp_btc(date(2015, 1, 1), end), "btc-usd-bitstamp.csv"),
    ]
    for venue, product, fetcher, filename in jobs:
        key = f"{venue}:{product}"
        try:
            rows = fetcher()
            write_csv(out / filename, rows)
            manifest["series"][key] = {"file": filename, "status": "ok", **series_summary(rows)}
            print(f"OK {key} rows={len(rows)} first={rows[0]['date'] if rows else None} last={rows[-1]['date'] if rows else None}")
        except Exception as exc:
            manifest["failures"].append({"source": key, "error": f"{type(exc).__name__}: {exc}"})
            manifest["series"][key] = {"file": filename, "status": "error", "error": f"{type(exc).__name__}: {exc}"}
            print(f"FAIL {key}: {exc}")

    (out / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {out / 'manifest.json'}")
    return 0 if manifest["series"].get("coinbase:BTC-USD", {}).get("status") == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
