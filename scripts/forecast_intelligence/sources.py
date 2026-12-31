"""Fail-closed data fetchers with on-disk caches.

A failed fetch never overwrites a cache and never substitutes a value: the manifest records the
error and the evidence engine grades the older observation as delayed or stale.
"""

from __future__ import annotations

import csv
import io
import json
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

from .common import DATA_DIR, iso, parse_day

USER_AGENT = "Paramaribo-Letter-ForecastIntelligence/1.0 (+https://www.paramariboletter.com/forecast-intelligence)"
FRED_SERIES = {
    # series id: history start
    "WALCL": "2018-01-01", "WTREGEN": "2018-01-01", "RRPONTSYD": "2018-01-01",
    "SOFR": "2018-04-02", "IORB": "2021-07-29",
    "DGS2": "2015-01-01", "DGS10": "2015-01-01", "DGS30": "2015-01-01",
    "IRLTLT01JPM156N": "2015-01-01", "DEXJPUS": "2015-01-01",
    "BAMLH0A0HYM2": "2015-01-01", "BAMLH0A3HYC": "2015-01-01",
    "VIXCLS": "2015-01-01", "SP500": "2015-01-01", "NASDAQCOM": "2015-01-01", "M2SL": "2015-01-01",
}
# Public Solana RPC endpoints, tried in order. Both rate-limit shared IPs; a failure leaves the field unavailable.
SOLANA_RPC = ["https://api.mainnet-beta.solana.com", "https://solana-rpc.publicnode.com"]
Fetcher = Callable[[str, dict[str, str] | None, bytes | None], bytes]


def http_fetch(url: str, headers: dict[str, str] | None = None, body: bytes | None = None, timeout: int = 45) -> bytes:
    req = urllib.request.Request(url, data=body, headers={"User-Agent": USER_AGENT, "Accept": "application/json, text/csv, */*",
                                                           **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _fetch_with_retry(fetch: Fetcher, url: str, headers: dict[str, str] | None = None, body: bytes | None = None,
                      attempts: int = 3) -> bytes:
    last: Exception | None = None
    for n in range(attempts):
        try:
            return fetch(url, headers, body)
        except Exception as exc:  # network, HTTP or timeout
            last = exc
            time.sleep(min(8, 2 ** n))
    raise RuntimeError(f"{type(last).__name__}: {last}")


# ----------------------------------------------------------------------------- cache helpers
def _write_csv(path: Path, header: list[str], rows: list[list[Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(header)
    w.writerows(rows)
    path.write_text(buf.getvalue(), encoding="utf-8")


def read_series_csv(path: Path, column: str = "value") -> list[tuple[date, float]]:
    if not path.exists():
        return []
    out = []
    with path.open(encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            d = parse_day(row.get("date"))
            try:
                v = float(row[column])
            except (KeyError, TypeError, ValueError):
                continue
            if d is not None:
                out.append((d, v))
    out.sort()
    return out


def load_manifest(data_dir: Path = DATA_DIR) -> dict[str, Any]:
    path = data_dir / "manifest.json"
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def save_manifest(manifest: dict[str, Any], data_dir: Path = DATA_DIR) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _merge(existing: list[tuple[date, float]], new: list[tuple[date, float]]) -> list[tuple[date, float]]:
    merged = dict(existing)
    merged.update(dict(new))
    return sorted(merged.items())


# ----------------------------------------------------------------------------- parsers (pure, tested)
def parse_fred_csv(text: str, series_id: str) -> list[tuple[date, float]]:
    out = []
    for row in csv.DictReader(io.StringIO(text)):
        raw = row.get(series_id)
        d = parse_day(row.get("observation_date") or row.get("DATE"))
        if d is None or raw in (None, "", "."):
            continue
        try:
            out.append((d, float(raw)))
        except ValueError:
            continue
    return sorted(out)


def parse_coinmetrics(payload: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for item in payload.get("data", []):
        d = parse_day(item.get("time"))
        try:
            price = float(item["PriceUSD"])
        except (KeyError, TypeError, ValueError):
            continue
        mvrv = None
        try:
            mvrv = float(item["CapMVRVCur"])
        except (KeyError, TypeError, ValueError):
            pass
        if d is not None and price > 0:
            rows.append({"date": d, "price": price, "mvrv": mvrv})
    return rows


def parse_coingecko_chart(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Keep only 00:00 UTC points (CoinGecko appends an intraday 'now' point).

    The 00:00 UTC point on day D+1 is stored as the close of day D, so CoinGecko rows line up
    with Coin Metrics' daily closes (whose day-D value is also fixed at 00:00 UTC on D+1).
    """
    vols = {int(ts): v for ts, v in payload.get("total_volumes", [])}
    caps = {int(ts): v for ts, v in payload.get("market_caps", [])}
    rows = []
    for ts, price in payload.get("prices", []):
        ts = int(ts)
        moment = datetime.fromtimestamp(ts / 1000, tz=timezone.utc)
        if moment.hour or moment.minute or moment.second:
            continue
        rows.append({"date": moment.date() - timedelta(days=1), "price": float(price),
                     "volume": vols.get(ts), "market_cap": caps.get(ts)})
    return rows


def parse_okx_depth(payload: dict[str, Any], band: float = 0.02) -> dict[str, Any]:
    data = (payload.get("data") or [{}])[0]
    bids = [(float(p), float(s)) for p, s, *_ in data.get("bids", [])]
    asks = [(float(p), float(s)) for p, s, *_ in data.get("asks", [])]
    if not bids or not asks:
        raise RuntimeError("order book is empty")
    mid = (bids[0][0] + asks[0][0]) / 2
    bid_reach = (mid - bids[-1][0]) / mid
    ask_reach = (asks[-1][0] - mid) / mid
    measured = min(band, bid_reach, ask_reach)
    bid_depth = sum(p * s for p, s in bids if p >= mid * (1 - measured))
    ask_depth = sum(p * s for p, s in asks if p <= mid * (1 + measured))
    ts = data.get("ts")
    return {"mid": mid, "band_pct": band * 100, "measured_band_pct": measured * 100,
            "bid_depth_2pct_usd": bid_depth, "ask_depth_2pct_usd": ask_depth,
            "book_levels": [len(bids), len(asks)],
            "as_of": iso(datetime.fromtimestamp(int(ts) / 1000, tz=timezone.utc)) if ts else None,
            "note": ("Depth measured inside ±{:.2f}% because the returned book did not reach ±2%.".format(measured * 100)
                     if measured < band else "Depth inside ±2% of mid.")}


def parse_solana_holders(largest: dict[str, Any], supply: dict[str, Any]) -> dict[str, Any]:
    accounts = (largest.get("result") or {}).get("value") or []
    total = float(((supply.get("result") or {}).get("value") or {}).get("uiAmountString") or 0)
    if not accounts or total <= 0:
        raise RuntimeError("largest-account or supply response is empty")
    amounts = sorted((float(a.get("uiAmountString") or a.get("uiAmount") or 0) for a in accounts), reverse=True)
    return {"accounts_returned": len(amounts), "onchain_supply": total,
            "top1_share": amounts[0] / total, "top10_share": sum(amounts[:10]) / total,
            "top20_share": sum(amounts[:20]) / total,
            "caveat": ("Largest token accounts, not holders: exchange hot wallets, custody, liquidity pools and the "
                       "vesting/treasury accounts all appear here. Concentration is an upper bound on any single owner.")}


# ----------------------------------------------------------------------------- refresh
def refresh(assets: dict[str, Any], now: datetime, data_dir: Path = DATA_DIR, fetch: Fetcher | None = None,
            pause: float = 2.5) -> dict[str, Any]:
    """Refresh every cache. Returns the manifest. Never raises for a single source failure."""
    fetch = fetch or (lambda url, headers, body: http_fetch(url, headers, body))
    manifest = load_manifest(data_dir)

    def record(key: str, ok: bool, url: str, rows: int | None = None, first: Any = None, last: Any = None, error: str | None = None) -> None:
        prev = manifest.get(key, {})
        entry = {"url": url, "attempted_at": iso(now), "status": "ok" if ok else "error"}
        if ok:
            entry.update({"retrieved_at": iso(now), "rows": rows, "first": iso(first) if first else None,
                          "last": iso(last) if last else None, "error": None})
        else:
            entry.update({"retrieved_at": prev.get("retrieved_at"), "rows": prev.get("rows"), "first": prev.get("first"),
                          "last": prev.get("last"), "error": error})
        manifest[key] = entry

    # FRED
    for sid, start in FRED_SERIES.items():
        url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?{urllib.parse.urlencode({'id': sid, 'cosd': start})}"
        path = data_dir / "fred" / f"{sid}.csv"
        try:
            rows = parse_fred_csv(_fetch_with_retry(fetch, url).decode("utf-8"), sid)
            if not rows:
                raise RuntimeError("no observations")
            merged = _merge(read_series_csv(path), rows)
            _write_csv(path, ["date", "value"], [[d.isoformat(), v] for d, v in merged])
            record(f"fred:{sid}", True, url, len(merged), merged[0][0], merged[-1][0])
        except Exception as exc:
            record(f"fred:{sid}", False, url, error=str(exc)[:200])

    # Coin Metrics BTC (paginated)
    params = urllib.parse.urlencode({"assets": "btc", "metrics": "PriceUSD,CapMVRVCur", "frequency": "1d",
                                     "start_time": "2010-07-18", "page_size": 10000})
    url = f"https://community-api.coinmetrics.io/v4/timeseries/asset-metrics?{params}"
    try:
        rows: list[dict[str, Any]] = []
        next_url: str | None = url
        pages = 0
        while next_url and pages < 5:
            payload = json.loads(_fetch_with_retry(fetch, next_url))
            rows.extend(parse_coinmetrics(payload))
            next_url = payload.get("next_page_url")
            pages += 1
        if len(rows) < 1000:
            raise RuntimeError(f"only {len(rows)} rows returned")
        rows.sort(key=lambda r: r["date"])
        _write_csv(data_dir / "btc-coinmetrics.csv", ["date", "price_usd", "mvrv"],
                   [[r["date"].isoformat(), r["price"], "" if r["mvrv"] is None else r["mvrv"]] for r in rows])
        record("coinmetrics:btc", True, url, len(rows), rows[0]["date"], rows[-1]["date"])
    except Exception as exc:
        record("coinmetrics:btc", False, url, error=str(exc)[:200])

    # CoinGecko markets (asset + comparables) and daily charts
    ids = []
    for cfg in assets.values():
        if cfg.get("coingecko_id"):
            ids.append(cfg["coingecko_id"])
        ids.extend(cfg.get("comparables", []))
    ids = sorted(set(ids))
    url = ("https://api.coingecko.com/api/v3/coins/markets?" +
           urllib.parse.urlencode({"vs_currency": "usd", "ids": ",".join(ids), "price_change_percentage": "30d,1y"}))
    try:
        payload = json.loads(_fetch_with_retry(fetch, url))
        if not isinstance(payload, list) or not payload:
            raise RuntimeError("empty markets response")
        (data_dir / "coingecko").mkdir(parents=True, exist_ok=True)
        (data_dir / "coingecko" / "markets.json").write_text(json.dumps(payload, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        record("coingecko:markets", True, url, len(payload))
    except Exception as exc:
        record("coingecko:markets", False, url, error=str(exc)[:200])
    for cfg in assets.values():
        cid = cfg.get("coingecko_id")
        if not cid:
            continue
        time.sleep(pause)
        url = f"https://api.coingecko.com/api/v3/coins/{cid}/market_chart?vs_currency=usd&days=365&interval=daily"
        path = data_dir / "coingecko" / f"{cid}-daily.csv"
        try:
            rows = parse_coingecko_chart(json.loads(_fetch_with_retry(fetch, url)))
            if len(rows) < 30:
                raise RuntimeError(f"only {len(rows)} daily points")
            existing = {}
            if path.exists():
                with path.open(encoding="utf-8") as fh:
                    for r in csv.DictReader(fh):
                        existing[r["date"]] = [r["date"], r["price"], r.get("volume", ""), r.get("market_cap", "")]
            for r in rows:
                existing[r["date"].isoformat()] = [r["date"].isoformat(), r["price"],
                                                   "" if r["volume"] is None else r["volume"],
                                                   "" if r["market_cap"] is None else r["market_cap"]]
            merged = [existing[k] for k in sorted(existing)]
            _write_csv(path, ["date", "price", "volume", "market_cap"], merged)
            record(f"coingecko:{cid}", True, url, len(merged), parse_day(merged[0][0]), parse_day(merged[-1][0]))
        except Exception as exc:
            record(f"coingecko:{cid}", False, url, error=str(exc)[:200])

    # OKX order books
    depth: dict[str, Any] = {}
    depth_path = data_dir / "okx-depth.json"
    if depth_path.exists():
        try:
            depth = json.loads(depth_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            depth = {}
    for sym, cfg in assets.items():
        inst = cfg.get("okx_spot")
        if not inst:
            continue
        url = f"https://www.okx.com/api/v5/market/books-full?instId={inst}&sz=5000"
        try:
            parsed = parse_okx_depth(json.loads(_fetch_with_retry(fetch, url)))
            depth[sym] = {"instrument": inst, **parsed}
            record(f"okx:{inst}", True, url, 1)
        except Exception as exc:
            depth.setdefault(sym, {})["error"] = str(exc)[:200]
            record(f"okx:{inst}", False, url, error=str(exc)[:200])
    depth_path.write_text(json.dumps(depth, indent=1, sort_keys=True) + "\n", encoding="utf-8")

    # Solana largest token accounts
    holders: dict[str, Any] = {}
    holders_path = data_dir / "solana-holders.json"
    if holders_path.exists():
        try:
            holders = json.loads(holders_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            holders = {}
    for sym, cfg in assets.items():
        if cfg.get("chain") != "solana" or not cfg.get("mint"):
            continue
        errors = []
        for url in SOLANA_RPC:
            try:
                def rpc(method: str, endpoint: str = url) -> dict[str, Any]:
                    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": [cfg["mint"]]}).encode()
                    return json.loads(_fetch_with_retry(fetch, endpoint, {"Content-Type": "application/json"}, body))
                parsed = parse_solana_holders(rpc("getTokenLargestAccounts"), rpc("getTokenSupply"))
                holders[sym] = {"mint": cfg["mint"], "as_of": iso(now), "endpoint": url, **parsed}
                record(f"solana:{sym}", True, url, parsed["accounts_returned"])
                break
            except Exception as exc:
                errors.append(f"{url}: {str(exc)[:120]}")
        else:
            holders.setdefault(sym, {})["error"] = "; ".join(errors)[:300]
            record(f"solana:{sym}", False, SOLANA_RPC[0], error="; ".join(errors)[:300])
    holders_path.write_text(json.dumps(holders, indent=1, sort_keys=True) + "\n", encoding="utf-8")

    save_manifest(manifest, data_dir)
    return manifest


# ----------------------------------------------------------------------------- loaders
def load_fred(data_dir: Path = DATA_DIR) -> dict[str, list[tuple[date, float]]]:
    return {sid: read_series_csv(data_dir / "fred" / f"{sid}.csv") for sid in FRED_SERIES}


def load_btc(data_dir: Path = DATA_DIR) -> tuple[list[tuple[date, float]], list[tuple[date, float]]]:
    return (read_series_csv(data_dir / "btc-coinmetrics.csv", "price_usd"),
            read_series_csv(data_dir / "btc-coinmetrics.csv", "mvrv"))


def load_coingecko_daily(cid: str, data_dir: Path = DATA_DIR) -> dict[str, list[tuple[date, float]]]:
    path = data_dir / "coingecko" / f"{cid}-daily.csv"
    return {"price": read_series_csv(path, "price"), "volume": read_series_csv(path, "volume")}


def load_json(name: str, data_dir: Path = DATA_DIR) -> Any:
    path = data_dir / name
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def load_farside(research_dir: Path) -> list[dict[str, Any]]:
    """Merge every research/farside-btc-*.csv; later files win on the same date."""
    rows: dict[str, dict[str, Any]] = {}
    for path in sorted(research_dir.glob("farside-btc-*.csv")):
        with path.open(encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                d = parse_day(r.get("date"))
                try:
                    total = float(r.get("total_usd_m"))
                except (TypeError, ValueError):
                    continue
                if d:
                    rows[d.isoformat()] = {"date": d.isoformat(), "total_usd_m": total, "file": path.name}
    return [rows[k] for k in sorted(rows)]


def coinmetrics_observed_at(day: date) -> str:
    """Coin Metrics' daily PriceUSD for day D is the close fixed at 00:00 UTC on D+1."""
    return iso(datetime(day.year, day.month, day.day, tzinfo=timezone.utc) + timedelta(days=1))
