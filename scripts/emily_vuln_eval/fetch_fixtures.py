#!/usr/bin/env python3
"""Fetch free public FRED, Fear & Greed, and stablecoin fixtures.

Tests never call this script. Re-running it needs network access. Failed
series are recorded in the manifest; values are never invented. OHLC fixtures
are reused from scripts/tail_risk_eval/fixtures/2026-12-31/.
"""

from __future__ import annotations

import csv
import json
import time
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

from .protocol import FIXTURE_DIR_NAME, LAST_COMPLETE_UTC_DAY

ROOT = Path(__file__).resolve().parents[2]
FIXTURE_ROOT = Path(__file__).resolve().parent / "fixtures" / FIXTURE_DIR_NAME
USER_AGENT = "Paramaribo-Letter-EmilyVulnEval/1.0 (+https://www.paramariboletter.com)"

FRED_SERIES = (
    "VIXCLS",
    "DGS10",
    "BAMLH0A0HYM2",
    "DCOILWTICO",
    "DTWEXBGS",
    "SP500",
    "NASDAQCOM",
    "PCEC96",
    "DSPIC96",
    "PSAVERT",
    "UMCSENT",
    "CPIAUCSL",
)


def http_get(url: str, timeout: int = 45) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def fetch_fred(series_id: str) -> list[tuple[str, float]]:
    url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}"
    text = http_get(url).decode("utf-8")
    rows: list[tuple[str, float]] = []
    reader = csv.DictReader(text.splitlines())
    for raw in reader:
        stamp = raw.get("observation_date") or raw.get("DATE")
        value = raw.get(series_id)
        if not stamp or value in (None, "", "."):
            continue
        day = date.fromisoformat(stamp)
        if day > LAST_COMPLETE_UTC_DAY:
            continue
        rows.append((day.isoformat(), float(value)))
    if not rows:
        raise RuntimeError(f"FRED {series_id} returned no usable rows")
    return rows


def fetch_fear_greed() -> list[tuple[str, int]]:
    payload = json.loads(http_get("https://api.alternative.me/fng/?limit=0&format=json").decode("utf-8"))
    rows = []
    for item in payload.get("data", []):
        day = datetime.fromtimestamp(int(item["timestamp"]), tz=timezone.utc).date()
        if day > LAST_COMPLETE_UTC_DAY:
            continue
        rows.append((day.isoformat(), int(item["value"])))
    rows.sort()
    if not rows:
        raise RuntimeError("Fear and Greed history is empty")
    return rows


def fetch_stablecoins() -> list[tuple[str, float]]:
    payload = json.loads(http_get("https://stablecoins.llama.fi/stablecoincharts/all").decode("utf-8"))
    rows = []
    for item in payload:
        day = datetime.fromtimestamp(int(item["date"]), tz=timezone.utc).date()
        if day > LAST_COMPLETE_UTC_DAY:
            continue
        supply = item.get("totalCirculatingUSD", {}).get("peggedUSD")
        if supply is None:
            supply = item.get("totalCirculating", {}).get("peggedUSD")
        if supply is None:
            continue
        rows.append((day.isoformat(), float(supply)))
    rows.sort()
    if not rows:
        raise RuntimeError("DefiLlama stablecoin history is empty")
    return rows


def write_csv(path: Path, header: tuple[str, str], rows: list[tuple[str, float | int]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(header)
        writer.writerows(rows)


def main() -> None:
    FIXTURE_ROOT.mkdir(parents=True, exist_ok=True)
    retrieved = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    manifest: dict = {
        "fixture_date": FIXTURE_DIR_NAME,
        "last_complete_utc_day": LAST_COMPLETE_UTC_DAY.isoformat(),
        "retrieved_at": retrieved,
        "note": "Free public series. Incomplete current UTC day excluded. Tests read these files and do not fetch.",
        "ohlc_reused_from": "scripts/tail_risk_eval/fixtures/2026-12-31/",
        "failures": [],
        "series": {},
    }
    fred_dir = FIXTURE_ROOT / "fred"
    for series_id in FRED_SERIES:
        try:
            rows = fetch_fred(series_id)
            write_csv(fred_dir / f"{series_id}.csv", ("date", "value"), rows)
            manifest["series"][f"fred:{series_id}"] = {
                "file": f"fred/{series_id}.csv",
                "first": rows[0][0],
                "last": rows[-1][0],
                "rows": len(rows),
                "status": "ok",
                "url": f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}",
            }
        except Exception as exc:  # record the failure; do not invent values
            manifest["failures"].append(f"fred:{series_id}: {exc}")
            manifest["series"][f"fred:{series_id}"] = {"status": "failed", "error": str(exc)}
        time.sleep(0.2)
    try:
        rows = fetch_fear_greed()
        write_csv(FIXTURE_ROOT / "fear-greed.csv", ("date", "value"), rows)
        manifest["series"]["alternative.me:fng"] = {
            "file": "fear-greed.csv",
            "first": rows[0][0],
            "last": rows[-1][0],
            "rows": len(rows),
            "status": "ok",
            "url": "https://api.alternative.me/fng/?limit=0&format=json",
        }
    except Exception as exc:
        manifest["failures"].append(f"fng: {exc}")
    try:
        rows = fetch_stablecoins()
        write_csv(FIXTURE_ROOT / "stablecoins-defillama.csv", ("date", "supply_usd"), rows)
        manifest["series"]["defillama:stablecoins"] = {
            "file": "stablecoins-defillama.csv",
            "first": rows[0][0],
            "last": rows[-1][0],
            "rows": len(rows),
            "status": "ok",
            "url": "https://stablecoins.llama.fi/stablecoincharts/all",
        }
    except Exception as exc:
        manifest["failures"].append(f"stablecoins: {exc}")
    (FIXTURE_ROOT / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"failures": manifest["failures"], "series": len(manifest["series"])}, indent=2))


if __name__ == "__main__":
    main()
