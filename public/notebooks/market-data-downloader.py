"""Market-history downloader v2: PENGU, BTC and meme coins, from Binance's public archive.

Run:  paste into a Google Colab cell and press play (or: python market-data-downloader.py)
Output: market_data.zip. No API key needed.
Resume: if it stops, run it again. Files already downloaded are re-checked and reused.

Prices are never changed, filled in or interpolated. Gaps stay gaps, and odd prices are
flagged in the quality folder but left in the data.
"""
import csv, hashlib, io, json, os, shutil, threading, time, urllib.error, urllib.request, zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
import numpy as np
import pandas as pd

VERSION = "2.2"
BASE = os.environ.get("BASE_URL", "https://data.binance.vision/data")
END = date.fromisoformat(os.environ["END"]) if "END" in os.environ else \
    datetime.now(timezone.utc).date() - timedelta(days=1)


def start(default):
    return max(date.fromisoformat(default), date.fromisoformat(os.environ.get("START", "2017-01-01")))


RECENT = start("2024-12-01")       # PENGU launched in December 2024
BTC_DAILY = start("2017-08-01")    # Binance's own first BTC trading month
MEMES_FROM = start("2019-07-01")   # full life of each meme coin, so early crashes are included
DEPTH_DAYS = 90                    # days of order-book depth and open interest
THREADS, TRIES = 16, 5
OUT = "market_data"

MAIN_MEMES = ["DOGE", "SHIB", "PEPE", "BONK", "WIF", "FLOKI", "PNUT", "POPCAT", "BOME", "GOAT"]
# Extra coins picked to include losers, not just survivors. Whether each one collapsed or
# stopped trading is worked out from the data (see quality/meme_coin_outcomes.csv).
EXTRA_MEMES = ["MYRO", "SLERF", "NEIROETH", "NEIRO", "RATS", "CAT", "CHEEMS", "MOG", "WHY", "HIPPO",
               "BAN", "DEGEN", "BRETT", "PONKE", "MEW", "TURBO", "PEOPLE", "MEME", "DOGS", "ACT",
               "MOODENG", "CHILLGUY", "TST", "BABYDOGE", "GRIFFAIN", "VINE", "MELANIA", "TRUMP",
               "FARTCOIN", "MUBARAK", "BROCCOLI714", "BROCCOLIF3B"]
# Some contracts are priced per 1,000 or 1,000,000 coins. Prices are kept as published;
# the manifest gives the multiplier.
SPOT_NAME = {"CAT": "1000CAT", "CHEEMS": "1000CHEEMS", "BABYDOGE": "1MBABYDOGE"}
FUT_NAME = {**SPOT_NAME, **{c: "1000" + c for c in ("SHIB", "PEPE", "BONK", "FLOKI", "RATS", "WHY")},
            "MOG": "1000000MOG"}

MARKETS = {"spot": "spot", "futures": "futures/um"}
STEP = {"1m": 60, "1h": 3600, "1d": 86400}
MOVE_FLAG = {"1m": 0.10, "1h": 0.30, "1d": 0.40}    # close-to-close move worth a look
RANGE_FLAG = {"1m": 0.20, "1h": 0.50, "1d": 1.00}   # high/low - 1 worth a look
GAP_FLAG = 0.05                                     # spot and futures closes this far apart
RAW = ["open_time", "open", "high", "low", "close", "volume", "close_time", "quote_volume",
       "trades", "taker_buy_volume", "taker_buy_quote_volume", "ignore"]
KEEP = ["open", "high", "low", "close", "volume", "quote_volume", "trades",
        "taker_buy_volume", "taker_buy_quote_volume"]

cache, index, lock = "raw_cache", {}, threading.Lock()
sources, datasets, summary, outcomes = {}, [], [], []
missing_rows, flag_frames, dup_frames, bad_frames, absent = [], [], [], [], []


# ---------- downloading: retry, checksum, resume ----------

def get(url):
    """File contents, or None if the archive has no such file. Retries anything else."""
    err = None
    for attempt in range(TRIES):
        wait = 2 ** attempt
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if e.code in (401, 403, 451):
                raise RuntimeError(f"access refused (HTTP {e.code})")
            err = e
            after = e.headers.get("Retry-After", "") if e.headers else ""
            wait = min(int(after), 120) if after.isdigit() else wait
        except Exception as e:
            err = e
        if attempt < TRIES - 1:
            time.sleep(wait)
    raise RuntimeError(f"{err} after {TRIES} tries")


def load_index():
    path = f"{cache}/index.jsonl"
    if os.path.exists(path):
        for line in open(path):
            try:
                e = json.loads(line)
                index[e["file"]] = e
            except (ValueError, KeyError):
                pass    # half-written line from an interrupted run


def fetch(rel):
    """Local path of one verified archive file; None if it doesn't exist or failed."""
    local = f"{cache}/{rel.replace('/', '__')}"
    known = index.get(rel)
    if known and os.path.exists(local):
        with open(local, "rb") as f:
            if hashlib.sha256(f.read()).hexdigest() == known["sha256"]:
                sources[rel] = {**known, "status": "ok"}
                return local
    try:
        for attempt in range(3):
            blob = get(f"{BASE}/{rel}")
            if blob is None:
                return None
            digest = hashlib.sha256(blob).hexdigest()
            check = get(f"{BASE}/{rel}.CHECKSUM")
            if check is None:
                if zipfile.ZipFile(io.BytesIO(blob)).testzip() is None:
                    verdict = "no checksum published"
                    break
            elif check.split()[0].decode().lower() == digest:
                verdict = "verified"
                break
        else:
            raise RuntimeError("checksum did not match after 3 downloads; file rejected")
        with open(local + ".part", "wb") as f:
            f.write(blob)
        os.replace(local + ".part", local)
        entry = {"file": rel, "sha256": digest, "bytes": len(blob), "checksum": verdict}
        with lock:
            index[rel] = entry
            with open(f"{cache}/index.jsonl", "a") as f:
                f.write(json.dumps(entry) + "\n")
        sources[rel] = {**entry, "status": "ok"}
        return local
    except Exception as e:
        sources[rel] = {"file": rel, "sha256": "", "bytes": 0, "checksum": "", "status": f"FAILED: {e}"}
        return None


def fetch_all(rels):
    with ThreadPoolExecutor(THREADS) as ex:
        return list(ex.map(fetch, rels))


def days(a, b):
    return [a + timedelta(n) for n in range((b - a).days + 1)]


def months(a, b):
    return [str(p) for p in pd.period_range(a, b, freq="M")]


def read_zip(path, **kw):
    with zipfile.ZipFile(path) as z, z.open(z.namelist()[0]) as f:
        return pd.read_csv(f, dtype=str, **kw)


# ---------- time ----------

def to_utc(col):
    """UTC times from seconds, ms, us or ns, decided value by value. Impossible values become NaT."""
    n = pd.to_numeric(col, errors="coerce")
    ok = n.notna() & (n > 0)
    v = n.where(ok, 0).astype("int64")
    ms = np.select([v < 10**11, v < 10**14, v < 10**17], [v * 1000, v, v // 1000], v // 10**6)
    t = pd.Series(pd.to_datetime(ms, unit="ms", utc=True), index=col.index)
    return t.where(ok & (t >= "2010-01-01") & (t < "2100-01-01"))


def text(t):
    return t.dt.strftime("%Y-%m-%d %H:%M:%S")


def last_positive_volume_index(volume):
    """Index of the last candle with volume > 0, or None when nothing traded."""
    traded = np.flatnonzero(np.asarray(volume, dtype=float) > 0)
    return int(traded[-1]) if len(traded) else None


def frozen_candle_count(n_rows, last_trade, tf):
    """Zero-volume candles after the last trade. No trades means every candle is frozen."""
    if n_rows <= 0:
        return 0
    if last_trade is None:
        return int(n_rows)
    frozen = int(n_rows) - 1 - int(last_trade)
    if frozen * STEP[tf] < 86400:
        return 0
    return frozen


def format_utc_iso(t):
    """ISO 8601 UTC timestamp, or empty when there was no trade."""
    if t is None or pd.isna(t):
        return ""
    ts = pd.Timestamp(t)
    ts = ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")
    return ts.strftime("%Y-%m-%dT%H:%M:%SZ")


def last_trade_cutoff(last_trade_utc):
    """Parse last_trade_utc. Date-only values keep the whole UTC day."""
    if last_trade_utc is None or pd.isna(last_trade_utc):
        return None
    raw = str(last_trade_utc).strip()
    if not raw or raw.lower() in {"nan", "none", "nat", "<na>"}:
        return None
    ts = pd.to_datetime(raw, utc=True)
    if len(raw) == 10 and raw[4] == "-" and raw[7] == "-":
        return ts + pd.Timedelta(days=1) - pd.Timedelta(microseconds=1)
    return ts


def trim_after_last_trade(df, last_trade_utc, time_col="time_utc"):
    """Keep candles at or before last_trade_utc. Empty last_trade_utc means no trades."""
    if df is None:
        return df
    cutoff = last_trade_cutoff(last_trade_utc)
    if cutoff is None or len(df) == 0:
        return df.iloc[0:0].copy()
    times = pd.to_datetime(df[time_col], utc=True)
    return df.loc[times <= cutoff].copy()


# ---------- candles ----------

def candle_files(market, sym, tf, first):
    root = f"{MARKETS[market]}/%s/klines/{sym}/{tf}/{sym}-{tf}-%s.zip"
    ms = months(first, END)
    got = fetch_all([root % ("monthly", m) for m in ms])
    have = [i for i, p in enumerate(got) if p]
    # Months with no monthly file are filled from daily files: gaps in the middle, the
    # newest months, and the month right after the last file (a coin may stop mid-month).
    if have:
        want = [i for i in range(have[0], len(ms)) if i not in have
                and (i <= have[-1] + 1 or have[-1] >= len(ms) - 3)]
    else:
        want = list(range(max(0, len(ms) - 2), len(ms)))
    failed = [i for i, m in enumerate(ms) if sources.get(root % ("monthly", m), {}).get("status", "ok") != "ok"]
    want = {ms[i] for i in {*want, *failed}}
    return [p for p in got if p] + \
        [p for p in fetch_all([root % ("daily", d) for d in days(first, END) if f"{d:%Y-%m}" in want]) if p]


def failed_files(prefix):
    return sum(k.startswith(prefix) and v["status"] != "ok" for k, v in sources.items())


def multiplier(sym):
    return 1_000_000 if sym.startswith(("1M", "1000000")) else 1000 if sym.startswith("1000") else 1


def write_table(df, folder, name, **info):
    os.makedirs(f"{OUT}/{folder}", exist_ok=True)
    path = f"{OUT}/{folder}/{name}.csv"
    df.to_csv(path, index=False)
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    first, last = df.time_utc.iloc[0], df.time_utc.iloc[-1]
    datasets.append({"file": f"{folder}/{name}.csv", **info, "rows": len(df), "first_utc": first, "last_utc": last,
                     "columns": list(df.columns), "bytes": os.path.getsize(path), "sha256": h.hexdigest()})
    print(f"{folder}/{name}: {len(df):,} rows, {first} to {last}", flush=True)


def candles(market, sym, tf, first, group):
    name = f"{market}_{sym}_{tf}"
    files = candle_files(market, sym, tf, first)
    broken = failed_files(f"{MARKETS[market]}/monthly/klines/{sym}/{tf}/") + \
        failed_files(f"{MARKETS[market]}/daily/klines/{sym}/{tf}/")
    if not files:
        absent.append({"dataset": name, "reason": "download failed" if broken else "not in the archive"})
        return None
    df = pd.concat([read_zip(p, header=None, names=RAW, usecols=range(12)) for p in files], ignore_index=True)
    df = df[df.open_time != "open_time"].reset_index(drop=True)     # header rows in newer files

    # Rows with an unreadable time can't be placed, so they are set aside and logged.
    df["t"] = to_utc(df.open_time)
    if df.t.isna().any():
        bad_frames.append(df[df.t.isna()].drop(columns="t").assign(dataset=name))
    unreadable = int(df.t.isna().sum())
    df = df[df.t.notna()]

    # Duplicates: exact copies are dropped; if two rows disagree, the first is kept and all are logged.
    dup = df[df.t.duplicated(keep=False)]
    copies = conflicts = 0
    if len(dup):
        extra = int(dup.t.duplicated().sum())
        uniq = dup.drop_duplicates(["t"] + KEEP)
        conflicts = int(uniq.t.duplicated().sum())
        copies = extra - conflicts
        clash = uniq[uniq.t.duplicated(keep=False)]
        if len(clash):
            dup_frames.append(clash[["t"] + KEEP].assign(dataset=name, kept=~clash.t.duplicated()))
        df = df.drop_duplicates("t")
    df = df.sort_values("t").reset_index(drop=True)
    for c in KEEP:
        df[c] = pd.to_numeric(df[c].astype(object), errors="coerce").astype(float)
    whole = df.trades.notna().all()
    if whole:
        df["trades"] = df.trades.astype("int64")

    # Missing candles
    step = pd.Timedelta(f"{STEP[tf]}s")
    delta = df.t.diff()
    gaps = df.index[delta > step]
    n_missing = 0
    for i in gaps:
        n = int(np.ceil(delta[i] / step)) - 1
        n_missing += n
        missing_rows.append({"dataset": name, "first_missing_utc": f"{df.t[i - 1] + step:%Y-%m-%d %H:%M:%S}",
                             "last_missing_utc": f"{df.t[i] - step:%Y-%m-%d %H:%M:%S}", "candles": n,
                             "close_before": df.close[i - 1], "open_after": df.open[i],
                             "move_across_gap_pct": round((df.open[i] / df.close[i - 1] - 1) * 100, 3)
                             if df.close[i - 1] > 0 else None})
    misaligned = int((df.t.dt.floor(step) != df.t).sum())

    # Abnormal values: flagged, never removed
    p = df[["open", "high", "low", "close"]]
    impossible = (p.isna().any(axis=1) | (p <= 0).any(axis=1) | (df.high < p.max(axis=1)) | (df.low > p.min(axis=1))
                  | (df[["volume", "quote_volume", "trades"]].isna() | (df[["volume", "quote_volume", "trades"]] < 0)).any(axis=1)
                  | (df.taker_buy_volume > df.volume * (1 + 1e-9)))
    move = df.close / df.close.shift().where(lambda s: s > 0) - 1
    spread = df.high / df.low.where(df.low > 0) - 1
    big_move, big_range = move.abs() > MOVE_FLAG[tf], spread > RANGE_FLAG[tf]
    kinds = {"impossible_values": impossible, "large_move": big_move, "large_range": big_range}
    hit = impossible | big_move | big_range
    if hit.any():
        why = pd.Series("", index=df.index[hit])
        for k, m in kinds.items():
            why = why + np.where(m[hit], k + ";", "")
        flag_frames.append(pd.DataFrame({
            "dataset": name, "time_utc": text(df.t[hit]), "why": why.str.rstrip(";"), **{c: df.loc[hit, c] for c in KEEP[:5]},
            "move_pct": (move[hit] * 100).round(3), "range_pct": (spread[hit] * 100).round(3),
            "follows_gap": (delta > step)[hit]}))

    # After a delisting the archive can keep repeating the last price with no trades.
    # Those rows are kept but counted, so a stopped coin isn't mistaken for a calm one.
    last_trade = last_positive_volume_index(df.volume)
    frozen = frozen_candle_count(len(df), last_trade, tf)
    last_trade_utc = format_utc_iso(df.t.iloc[last_trade]) if last_trade is not None else ""
    ended = bool(frozen) or last_trade is None or df.t.iloc[-1].date() < END - timedelta(days=7)
    status = "INCOMPLETE" if broken else \
        "REVIEW" if (n_missing or conflicts or unreadable or misaligned or frozen or impossible.any()) else "OK"
    summary.append({"dataset": name, "status": status, "rows": len(df), "first_utc": f"{df.t.iloc[0]:%Y-%m-%d %H:%M}",
                    "last_utc": f"{df.t.iloc[-1]:%Y-%m-%d %H:%M}", "missing_candles": n_missing, "gaps": len(gaps),
                    "exact_duplicates_dropped": copies, "conflicting_duplicates": conflicts,
                    "unreadable_rows": unreadable, "misaligned_times": misaligned,
                    "impossible_values": int(impossible.sum()), "large_moves": int(big_move.sum()),
                    "large_ranges": int(big_range.sum()), "zero_volume_candles": int((df.volume == 0).sum()),
                    "frozen_after_last_trade": frozen,
                    "failed_files": broken, "spot_futures_gaps": 0})
    if group == "meme":
        peak = df.high.idxmax()
        after = df.low[peak:].min()
        outcomes.append({"dataset": name, "first_utc": f"{df.t.iloc[0]:%Y-%m-%d}", "last_utc": f"{df.t.iloc[-1]:%Y-%m-%d}",
                         "last_trade_utc": last_trade_utc, "stopped_trading": ended,
                         "data_stops_early": ended,  # deprecated alias of stopped_trading
                         "peak_utc": f"{df.t[peak]:%Y-%m-%d}", "peak_high": df.high[peak],
                         "last_close": df.close.iloc[-1],
                         "drop_peak_to_low_pct": round((after / df.high[peak] - 1) * 100, 1),
                         "drop_peak_to_last_pct": round((df.close.iloc[-1] / df.high[peak] - 1) * 100, 1),
                         "fell_90pct_or_more": bool(after <= df.high[peak] * 0.1)})
    out = df[KEEP].copy()
    out.insert(0, "time_utc", text(df.t))
    write_table(out, "candles", name, kind="candles", market=market, symbol=sym, interval=tf, group=group,
                price_multiplier=multiplier(sym), source_files=len(files), failed_files=broken)
    return df.set_index("t").close / multiplier(sym)


def both_markets(coin, tf, first, group):
    names = {"spot": SPOT_NAME.get(coin, coin) + "USDT", "futures": FUT_NAME.get(coin, coin) + "USDT"}
    c = {m: candles(m, s, tf, first, group) for m, s in names.items()}
    if c["spot"] is None or c["futures"] is None:
        return
    j = pd.concat([c["spot"].rename("spot"), c["futures"].rename("fut")], axis=1, join="inner")
    gap = j.fut / j.spot.where(j.spot > 0) - 1
    hit = gap.abs() > GAP_FLAG
    for s in summary:
        if s["dataset"] in (f"spot_{names['spot']}_{tf}", f"futures_{names['futures']}_{tf}"):
            s["spot_futures_gaps"] = int(hit.sum())
    if hit.any():
        flag_frames.append(pd.DataFrame({
            "dataset": f"spot_vs_futures_{coin}_{tf}", "time_utc": j.index[hit].strftime("%Y-%m-%d %H:%M:%S"),
            "why": "spot_futures_gap", "close": j.spot[hit].values, "futures_close": j.fut[hit].values,
            "move_pct": (gap[hit] * 100).round(3).values}))


# ---------- funding, open interest, order-book depth ----------

def funding(sym):
    root = f"futures/um/monthly/fundingRate/{sym}/"
    files = [p for p in fetch_all([f"{root}{sym}-fundingRate-{m}.zip" for m in months(RECENT, END)]) if p]
    side_table(sym, "funding", files, failed_files(root), "calc_time")


def daily_table(sym, kind, label, time_col):
    root = f"futures/um/daily/{kind}/{sym}/"
    files = [p for p in fetch_all([f"{root}{sym}-{kind}-{d}.zip"
                                   for d in days(max(RECENT, END - timedelta(DEPTH_DAYS - 1)), END)]) if p]
    side_table(sym, label, files, failed_files(root), time_col)


def side_table(sym, label, files, broken, time_col):
    name = f"futures_{sym}_{label}"
    if not files:
        absent.append({"dataset": name, "reason": "download failed" if broken else "not in the archive"})
        return
    df = pd.concat([read_zip(p) for p in files], ignore_index=True)
    t = to_utc(df[time_col])
    written = t.isna()      # some files hold "2025-01-01 00:05:00", already in UTC
    t = t.mask(written, pd.to_datetime(df[time_col].where(written), utc=True, errors="coerce", format="mixed"))
    if t.isna().any():
        bad_frames.append(df[t.isna()].assign(dataset=name))
    unreadable = int(t.isna().sum())
    df = df.drop(columns=time_col)
    df.insert(0, "time_utc", text(t))
    df = df[t.notna()]
    n = len(df)
    df = df.drop_duplicates().sort_values("time_utc", kind="stable")
    summary.append({"dataset": name, "status": "INCOMPLETE" if broken else "REVIEW" if unreadable else "OK",
                    "rows": len(df), "first_utc": df.time_utc.iloc[0][:16], "last_utc": df.time_utc.iloc[-1][:16],
                    "exact_duplicates_dropped": n - len(df), "unreadable_rows": unreadable, "failed_files": broken})
    write_table(df, "futures_extra", name, kind=label, market="futures", symbol=sym,
                source_files=len(files), failed_files=broken)


# ---------- reports ----------

def write_reports():
    q = f"{OUT}/quality"
    os.makedirs(q, exist_ok=True)

    def table(name, frames, cols):
        df = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=cols)
        df.to_csv(f"{q}/{name}.csv", index=False)
        return df

    dups = [d.assign(time_utc=text(d.t)).drop(columns="t") for d in dup_frames]
    table("missing_candles", [pd.DataFrame(missing_rows)] if missing_rows else [], ["dataset", "first_missing_utc", "candles"])
    table("flagged_candles", flag_frames, ["dataset", "time_utc", "why"])
    table("conflicting_duplicates", dups, ["dataset", "time_utc", "kept"])
    table("unreadable_rows", bad_frames, ["dataset"])
    table("meme_coin_outcomes", [pd.DataFrame(outcomes)] if outcomes else [], ["dataset"])
    table("unavailable", [pd.DataFrame(absent)] if absent else [], ["dataset", "reason"])
    s = pd.DataFrame(summary)
    s.to_csv(f"{q}/summary.csv", index=False)
    src = pd.DataFrame(sorted(sources.values(), key=lambda e: e["file"]))
    src.insert(0, "url", BASE + "/" + src.file)
    src.to_csv(f"{OUT}/source_files.csv", index=False)

    ok = src[src.status == "ok"]
    failed = src[src.status != "ok"]
    counts = {"source_files_used": len(ok), "checksum_verified": int((ok.checksum == "verified").sum()),
              "no_checksum_published": int((ok.checksum != "verified").sum()), "failed": len(failed)}
    with open(f"{OUT}/manifest.json", "w") as f:
        json.dump({"script_version": VERSION, "created_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
                   "source": BASE, "data_through": str(END), "timezone": "UTC", "interpolated_or_filled_values": 0,
                   "source_file_counts": counts, "datasets": datasets, "unavailable": absent}, f, indent=1)

    o = pd.DataFrame(outcomes)
    verdict = s.status.value_counts().to_dict()
    lines = ["# Data-quality report", "", f"Data through {END} (UTC). Script version {VERSION}.", "",
             f"- Datasets: {len(s)} ({', '.join(f'{v} {k}' for k, v in verdict.items())})",
             f"- Source files: {counts['source_files_used']} used, {counts['checksum_verified']} checksum-verified, "
             f"{counts['no_checksum_published']} with no published checksum, {counts['failed']} failed",
             f"- Missing candles: {int(s.missing_candles.sum()):,}. None were filled in.",
             f"- Conflicting duplicate candles: {int(s.conflicting_duplicates.sum()):,}",
             f"- Impossible values: {int(s.impossible_values.sum()):,}; large moves: {int(s.large_moves.sum()):,}. "
             "All flagged rows are still in the data.",
             "", "INCOMPLETE = a download failed, so run the script again. REVIEW = gaps, conflicts or bad values to look at.",
             "", "## Datasets needing attention", ""]
    todo = s[s.status != "OK"]
    lines += [f"- {r.dataset}: {r.status}; missing {0 if pd.isna(r.missing_candles) else int(r.missing_candles)}, "
              f"failed files {int(r.failed_files)}, "
              f"frozen after last trade {0 if pd.isna(r.frozen_after_last_trade) else int(r.frozen_after_last_trade)}" for r in todo.itertuples()] or ["None."]
    lines += ["", "## Meme-coin outcomes", ""]
    if len(o):
        lines += [f"- {len(o)} datasets; {int(o.fell_90pct_or_more.sum())} fell 90% or more from peak",
                  "- Stopped trading (delisted, renamed or moved): " +
                  (", ".join(
                      f"{r.dataset} ({r.last_trade_utc if str(r.last_trade_utc).strip() else 'no trades'})"
                      for r in o[o.stopped_trading].itertuples()) or "none")]
    lines += ["", "## Known limits", "",
              "- Binance only. Coins that failed before Binance listed them are not here, so survivorship bias is reduced, not removed.",
              "- A coin's history starts at its Binance listing, not its launch.",
              "- Binance's BTC history starts in August 2017.",
              "- The coin list was picked by hand.",
              "- Volume is Binance's own, not the whole market's.",
              "- Some delisted contracts keep repeating their last price with no volume. last_trade_utc is a full UTC timestamp (ISO 8601). Drop candles whose time_utc is after last_trade_utc in meme_coin_outcomes.csv before measuring risk. An empty last_trade_utc means the selected history has no trades, so every candle is frozen.",
              "- data_stops_early is a deprecated alias of stopped_trading and is kept so older scripts keep working.",
              "- Liquidation history is not included.",
              "- Large moves can be real. Check flagged_candles.csv, and compare spot with futures, before excluding anything.",
              "", "## Unavailable", ""]
    lines += [f"- {a['dataset']}: {a['reason']}" for a in absent] or ["None."]
    with open(f"{q}/quality_report.md", "w") as f:
        f.write("\n".join(lines) + "\n")
    print("\n" + "\n".join(lines[4:10]))
    if len(failed):
        print(f"\n{len(failed)} files failed. Run the script again to retry just those.")


def guard(label, fn, *args):
    """One badly formatted dataset is reported and skipped instead of ending the whole run."""
    try:
        fn(*args)
    except Exception as e:
        absent.append({"dataset": label, "reason": f"could not be processed: {type(e).__name__}: {e}"})
        print(f"PROBLEM {label}: {type(e).__name__}: {e}", flush=True)


def main():
    os.makedirs(cache, exist_ok=True)
    load_index()
    print(f"{len(index)} files already downloaded" if index else "Starting fresh")

    try:
        found = get(f"{BASE}/spot/monthly/klines/BTCUSDT/1d/BTCUSDT-1d-{months(BTC_DAILY, END)[0]}.zip")
    except RuntimeError as e:
        raise SystemExit(f"Can't reach Binance's archive: {e}. Nothing was downloaded.")
    if found is None:
        raise SystemExit("Binance's archive has no file where one was expected; its layout may have changed.")
    shutil.rmtree(OUT, ignore_errors=True)

    guard("BTC 1d", both_markets, "BTC", "1d", BTC_DAILY, "main")
    for tf in ("1h", "1m"):
        for coin in ("PENGU", "BTC"):
            guard(f"{coin} {tf}", both_markets, coin, tf, RECENT, "main")
    for coin in MAIN_MEMES + EXTRA_MEMES:
        guard(f"{coin} 1h", both_markets, coin, "1h", MEMES_FROM, "meme")
    for sym in ("PENGUUSDT", "BTCUSDT"):
        guard(f"{sym} funding", funding, sym)
        guard(f"{sym} open_interest", daily_table, sym, "metrics", "open_interest", "create_time")
        guard(f"{sym} book_depth", daily_table, sym, "bookDepth", "book_depth", "timestamp")
    write_reports()

    shutil.make_archive("market_data", "zip", OUT)
    with zipfile.ZipFile("market_data.zip") as z:
        assert z.testzip() is None
    print(f"\nSaved market_data.zip ({os.path.getsize('market_data.zip') / 1e6:.0f} MB)")
    print("FINISHED. In Colab, run Step 2 to save the zip.")


if __name__ == "__main__":
    main()
