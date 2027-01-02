#!/usr/bin/env python3
"""HS-365 probabilities for Issue 41 binary forecasts.

Pre-specified method. Do not edit the probabilities by judgement.

Sample
    Coinbase Exchange BTC-USD UTC daily candles. The sample ends on the last
    completed UTC candle before recording: 2027-01-01. The unfinished
    2027-01-02 candle is excluded.

    For each of the 365 completed days ending 2027-01-01:
      log_return_t = ln(close_t / close_{t-1})
      low_open_ratio_t = low_t / open_t

Paths
    Use every overlapping consecutive block of length L inside that 365-day
    sample (no resampling, no seed). Start each path at the 2027-01-01 close.
    Day 1 of every path is the gap day 2027-01-02: it moves the simulated
    price, and it is not counted toward resolution. Resolution days are
    2027-01-03 onward.

    Simulated open_t = previous simulated close (Coinbase UTC daily opens
    match the prior close on this series). Simulated close_t = open_t *
    exp(sampled log return). Simulated low_t = open_t * sampled low/open
    ratio.

Questions
    q1: any simulated close on 2027-01-03 through 2027-01-09 strictly above
        50000.00. L = 8 (gap day + 7 resolution days).
    q2: any simulated daily low on 2027-01-03 through 2027-01-31 strictly
        below 40810.66. Path minimum of those lows, not the terminal close.
        L = 30 (gap day + 29 resolution days).

Published probability
    hits / n_paths, rounded to the nearest whole percent (half up). The
    complementary outcome is 100 minus that percent. Label: model-derived
    (HS-365), no editorial adjustment.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESEARCH = ROOT / "research"
INPUT_CSV = RESEARCH / "2027-01-01-the-wick-came-back-hs365-input.csv"
OUTPUT_CSV = RESEARCH / "2027-01-01-the-wick-came-back-hs365-output.csv"
SUMMARY_JSON = RESEARCH / "2027-01-01-the-wick-came-back-hs365-summary.json"

SAMPLE_END = date(2027, 1, 1)
SAMPLE_DAYS = 365
START_CLOSE_DATE = date(2027, 1, 1)
GAP_DAY = date(2027, 1, 2)
Q1_FIRST = date(2027, 1, 3)
Q1_LAST = date(2027, 1, 9)
Q2_FIRST = date(2027, 1, 3)
Q2_LAST = date(2027, 1, 31)
Q1_THRESHOLD = 50000.00
Q2_THRESHOLD = 40810.66
COINBASE_URL = (
    "https://api.exchange.coinbase.com/products/BTC-USD/candles"
    "?granularity=86400&start={start}&end={end}"
)
PROBABILITY_LABEL = "model-derived (HS-365), no editorial adjustment"


def daterange(first: date, last: date) -> list[date]:
    days = []
    cur = first
    while cur <= last:
        days.append(cur)
        cur += timedelta(days=1)
    return days


def fetch_coinbase_daily(start: datetime, end: datetime) -> list[dict]:
    """Fetch Coinbase daily candles. Coinbase returns at most 300 rows."""
    rows: dict[str, dict] = {}
    cursor = start
    while cursor < end:
        chunk_end = min(cursor + timedelta(days=300), end)
        url = COINBASE_URL.format(
            start=cursor.strftime("%Y-%m-%dT%H:%M:%SZ"),
            end=chunk_end.strftime("%Y-%m-%dT%H:%M:%SZ"),
        )
        req = urllib.request.Request(url, headers={"User-Agent": "paramaribo-letter-hs365"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            payload = json.loads(resp.read().decode())
        if not isinstance(payload, list):
            raise SystemExit(f"unexpected Coinbase payload from {url}")
        for item in payload:
            ts, low, high, opn, close, volume = item
            day = datetime.fromtimestamp(ts, tz=timezone.utc).date()
            rows[day.isoformat()] = {
                "date": day.isoformat(),
                "open": float(opn),
                "high": float(high),
                "low": float(low),
                "close": float(close),
                "volume": float(volume),
            }
        cursor = chunk_end
    return [rows[k] for k in sorted(rows)]


def write_input_csv(rows: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=["date", "open", "high", "low", "close", "volume"])
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def read_input_csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as fh:
        rows = []
        for raw in csv.DictReader(fh):
            rows.append(
                {
                    "date": raw["date"],
                    "open": float(raw["open"]),
                    "high": float(raw["high"]),
                    "low": float(raw["low"]),
                    "close": float(raw["close"]),
                    "volume": float(raw["volume"]),
                }
            )
    return rows


def completed_sample(rows: list[dict]) -> tuple[list[dict], float]:
    by_day = {date.fromisoformat(r["date"]): r for r in rows}
    if SAMPLE_END not in by_day:
        raise SystemExit(f"missing completed candle {SAMPLE_END.isoformat()}")
    sample_days = daterange(SAMPLE_END - timedelta(days=SAMPLE_DAYS - 1), SAMPLE_END)
    prior = SAMPLE_END - timedelta(days=SAMPLE_DAYS)
    if prior not in by_day:
        raise SystemExit(f"missing prior close {prior.isoformat()} needed for the first log return")
    missing = [d.isoformat() for d in sample_days if d not in by_day]
    if missing:
        raise SystemExit("missing completed candles: " + ", ".join(missing))
    sample = [by_day[d] for d in sample_days]
    for row in sample:
        if row["open"] <= 0 or row["close"] <= 0 or row["low"] <= 0:
            raise SystemExit(f"non-positive OHLC on {row['date']}")
        if row["low"] > row["open"] or row["low"] > row["close"]:
            raise SystemExit(f"low is above open or close on {row['date']}")
    return sample, float(by_day[prior]["close"])


def sample_features(sample: list[dict], prior_close: float) -> tuple[list[float], list[float]]:
    log_returns = []
    low_open = []
    prev = prior_close
    for row in sample:
        log_returns.append(math.log(row["close"] / prev))
        low_open.append(row["low"] / row["open"])
        prev = row["close"]
    return log_returns, low_open


def round_half_up_pct(fraction: float) -> int:
    return int(math.floor(fraction * 100.0 + 0.5))


def simulate_path(
    start_close: float,
    log_returns: list[float],
    low_open: list[float],
    start_idx: int,
    path_days: list[date],
) -> list[dict]:
    price = start_close
    out = []
    for offset, day in enumerate(path_days):
        i = start_idx + offset
        open_px = price
        close_px = open_px * math.exp(log_returns[i])
        low_px = open_px * low_open[i]
        out.append(
            {
                "date": day.isoformat(),
                "open": open_px,
                "close": close_px,
                "low": low_px,
                "in_resolution": day >= Q1_FIRST,
            }
        )
        price = close_px
    return out


def evaluate(sample: list[dict], prior_close: float, start_close: float) -> dict:
    log_returns, low_open = sample_features(sample, prior_close)
    q1_days = daterange(GAP_DAY, Q1_LAST)
    q2_days = daterange(GAP_DAY, Q2_LAST)
    q1_len = len(q1_days)
    q2_len = len(q2_days)
    if q1_len != 8 or q2_len != 30:
        raise SystemExit("path lengths do not match the pre-specified windows")

    q1_paths = []
    q1_hits = 0
    for start_idx in range(0, SAMPLE_DAYS - q1_len + 1):
        path = simulate_path(start_close, log_returns, low_open, start_idx, q1_days)
        resolution = [step for step in path if date.fromisoformat(step["date"]) >= Q1_FIRST]
        hit = any(step["close"] > Q1_THRESHOLD for step in resolution)
        q1_hits += int(hit)
        q1_paths.append(
            {
                "question": "q1-close-above-50k",
                "path_index": start_idx,
                "sample_start": sample[start_idx]["date"],
                "sample_end": sample[start_idx + q1_len - 1]["date"],
                "hit": int(hit),
                "max_resolution_close": max(step["close"] for step in resolution),
                "min_resolution_low": min(step["low"] for step in resolution),
                "gap_day_close": path[0]["close"],
            }
        )

    q2_paths = []
    q2_hits = 0
    for start_idx in range(0, SAMPLE_DAYS - q2_len + 1):
        path = simulate_path(start_close, log_returns, low_open, start_idx, q2_days)
        resolution = [step for step in path if date.fromisoformat(step["date"]) >= Q2_FIRST]
        path_min_low = min(step["low"] for step in resolution)
        hit = path_min_low < Q2_THRESHOLD
        q2_hits += int(hit)
        q2_paths.append(
            {
                "question": "q2-trade-below-40810",
                "path_index": start_idx,
                "sample_start": sample[start_idx]["date"],
                "sample_end": sample[start_idx + q2_len - 1]["date"],
                "hit": int(hit),
                "max_resolution_close": max(step["close"] for step in resolution),
                "min_resolution_low": path_min_low,
                "gap_day_close": path[0]["close"],
            }
        )

    q1_frac = q1_hits / len(q1_paths)
    q2_frac = q2_hits / len(q2_paths)
    return {
        "method": "HS-365",
        "probability_label": PROBABILITY_LABEL,
        "sample_end": SAMPLE_END.isoformat(),
        "sample_days": SAMPLE_DAYS,
        "start_close": start_close,
        "start_close_date": START_CLOSE_DATE.isoformat(),
        "gap_day": GAP_DAY.isoformat(),
        "q1": {
            "id": "q1-close-above-50k",
            "n_paths": len(q1_paths),
            "hits": q1_hits,
            "raw_probability": q1_frac,
            "published_probability_pct": round_half_up_pct(q1_frac),
            "threshold": Q1_THRESHOLD,
            "resolution_first": Q1_FIRST.isoformat(),
            "resolution_last": Q1_LAST.isoformat(),
        },
        "q2": {
            "id": "q2-trade-below-40810",
            "n_paths": len(q2_paths),
            "hits": q2_hits,
            "raw_probability": q2_frac,
            "published_probability_pct": round_half_up_pct(q2_frac),
            "threshold": Q2_THRESHOLD,
            "resolution_first": Q2_FIRST.isoformat(),
            "resolution_last": Q2_LAST.isoformat(),
        },
        "paths": q1_paths + q2_paths,
    }


def write_output_csv(result: dict, path: Path) -> None:
    fieldnames = [
        "question",
        "path_index",
        "sample_start",
        "sample_end",
        "hit",
        "max_resolution_close",
        "min_resolution_low",
        "gap_day_close",
    ]
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for row in result["paths"]:
            writer.writerow(row)
        writer.writerow(
            {
                "question": "q1-summary",
                "path_index": result["q1"]["n_paths"],
                "sample_start": "",
                "sample_end": SAMPLE_END.isoformat(),
                "hit": result["q1"]["hits"],
                "max_resolution_close": result["q1"]["raw_probability"],
                "min_resolution_low": result["q1"]["published_probability_pct"],
                "gap_day_close": result["start_close"],
            }
        )
        writer.writerow(
            {
                "question": "q2-summary",
                "path_index": result["q2"]["n_paths"],
                "sample_start": "",
                "sample_end": SAMPLE_END.isoformat(),
                "hit": result["q2"]["hits"],
                "max_resolution_close": result["q2"]["raw_probability"],
                "min_resolution_low": result["q2"]["published_probability_pct"],
                "gap_day_close": result["start_close"],
            }
        )


def main() -> int:
    parser = argparse.ArgumentParser(description="Compute Issue 41 HS-365 forecast probabilities")
    parser.add_argument(
        "--fetch",
        action="store_true",
        help="Refresh the input candle CSV from Coinbase. Incomplete days after 2027-01-01 are dropped.",
    )
    args = parser.parse_args()

    retrieved_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    if args.fetch or not INPUT_CSV.exists():
        start = datetime(2025, 12, 1, tzinfo=timezone.utc)
        end = datetime(2027, 1, 2, tzinfo=timezone.utc)  # exclusive of unfinished 2 Jan when filtered below
        fetched = fetch_coinbase_daily(start, end + timedelta(days=1))
        completed = [row for row in fetched if date.fromisoformat(row["date"]) <= SAMPLE_END]
        write_input_csv(completed, INPUT_CSV)
        print(f"wrote {INPUT_CSV.relative_to(ROOT)} rows {len(completed)} retrieved_at {retrieved_at}")

    rows = read_input_csv(INPUT_CSV)
    if any(date.fromisoformat(r["date"]) > SAMPLE_END for r in rows):
        raise SystemExit("input CSV contains a candle after 2027-01-01; refusing hindsight bars")
    sample, prior_close = completed_sample(rows)
    start_close = float(next(r["close"] for r in rows if r["date"] == START_CLOSE_DATE.isoformat()))
    result = evaluate(sample, prior_close, start_close)
    write_output_csv(result, OUTPUT_CSV)
    summary = {k: v for k, v in result.items() if k != "paths"}
    summary["input_csv"] = str(INPUT_CSV.relative_to(ROOT))
    summary["output_csv"] = str(OUTPUT_CSV.relative_to(ROOT))
    summary["prior_close_for_first_return"] = prior_close
    summary["computed_at"] = retrieved_at
    SUMMARY_JSON.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))
    print(f"wrote {OUTPUT_CSV.relative_to(ROOT)}")
    print(f"wrote {SUMMARY_JSON.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
