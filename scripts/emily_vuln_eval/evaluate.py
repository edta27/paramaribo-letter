"""Run the frozen Emily vulnerability evaluation. No network access."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from .data import (
    asof_value,
    load_btc_ohlc,
    load_fear_greed,
    load_fred,
    load_manifest,
    load_published_history,
    load_stablecoins,
)
from .events import index_ohlc, label_origin, realized_vol, trailing_closes, trailing_drawdown
from .metrics import (
    apply_logistic,
    average_precision,
    block_bootstrap_auc,
    brier_score,
    fit_logistic,
    permutation_auc,
    roc_auc,
    wilson_interval,
)
from .protocol import (
    ALARM_THRESHOLD,
    BACKUP_VENUE,
    BOOTSTRAP_BLOCK_DAYS,
    BUCKETS,
    CLAIMED_HORIZON,
    CLAIMED_MEASURE,
    CLAIMED_NOT,
    FRED_LAG_DAYS,
    HORIZON_STATEMENT,
    HY_CHANGE_OBS,
    LAST_COMPLETE_UTC_DAY,
    LEAD_LOOKBACK_DAYS,
    PERMUTATION_DRAWS,
    PERMUTATION_SEED,
    PRIMARY_SCORE,
    PRIMARY_TARGETS,
    PRIMARY_VENUE,
    PROTOCOL_FROZEN_ON,
    PROTOCOL_ID,
    PUBLISHED_DEV_END,
    PUBLISHED_SCORES,
    PUBLISHED_TEST_END,
    PUBLISHED_TEST_START,
    RECON_DEV_END,
    RECON_DEV_START,
    RECON_TEST_END,
    RECON_TEST_START,
    TRAIL_DD_DAYS,
    TRAIL_VOL_DAYS,
)
from .reconstruct import reconstruct_origin

FRED_IDS = (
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


def target_horizon(name: str) -> int:
    if name.endswith("_7d") or name.endswith("_7d_20"):
        return 7
    return 30


def segment_for(origin: date, horizon: int, dev_end: date, test_start: date, test_end: date) -> str | None:
    window_end = origin + timedelta(days=horizon)
    if window_end > LAST_COMPLETE_UTC_DAY:
        return None
    if origin <= dev_end and window_end <= dev_end:
        return "development"
    if test_start <= origin <= test_end and window_end <= LAST_COMPLETE_UTC_DAY:
        return "test"
    return None


def _rate(labels: list[int]) -> dict[str, Any]:
    n = len(labels)
    k = sum(labels)
    ci = wilson_interval(k, n)
    return {"n": n, "events": k, "rate": (k / n) if n else None, "wilson95": list(ci) if ci else None}


def _score_block(rows: list[dict[str, Any]], score_key: str, target: str, fit_rows: list[dict[str, Any]]) -> dict[str, Any]:
    usable = [r for r in rows if r.get(score_key) is not None and r.get(target) in (0, 1)]
    scores = [float(r[score_key]) for r in usable]
    labels = [int(r[target]) for r in usable]
    fit_usable = [r for r in fit_rows if r.get(score_key) is not None and r.get(target) in (0, 1)]
    coef = fit_logistic([float(r[score_key]) for r in fit_usable], [int(r[target]) for r in fit_usable])
    probs = [apply_logistic(coef, s) for s in scores] if coef else None
    base = (sum(int(r[target]) for r in fit_usable) / len(fit_usable)) if fit_usable else None
    base_probs = [base] * len(labels) if base is not None else None
    return {
        "n": len(usable),
        "event_rate": _rate(labels),
        "roc_auc": roc_auc(scores, labels),
        "roc_auc_bootstrap": block_bootstrap_auc(scores, labels),
        "average_precision": average_precision(scores, labels),
        "permutation": permutation_auc(scores, labels, PERMUTATION_DRAWS, PERMUTATION_SEED),
        "logistic_dev": None if coef is None else {"intercept": coef[0], "slope": coef[1]},
        "brier": None if probs is None else brier_score(probs, labels),
        "brier_base_rate": None if base_probs is None else brier_score(base_probs, labels),
        "mean_score_event": (sum(s for s, y in zip(scores, labels) if y == 1) / sum(labels)) if sum(labels) else None,
        "mean_score_nonevent": (sum(s for s, y in zip(scores, labels) if y == 0) / (len(labels) - sum(labels))) if labels and sum(labels) < len(labels) else None,
    }


def _benchmark_block(rows: list[dict[str, Any]], key: str, target: str, fit_rows: list[dict[str, Any]], invert: bool = False) -> dict[str, Any]:
    usable = [r for r in rows if r.get(key) is not None and r.get(target) in (0, 1)]
    raw = [float(r[key]) for r in usable]
    scores = [-x for x in raw] if invert else raw
    labels = [int(r[target]) for r in usable]
    fit_usable = [r for r in fit_rows if r.get(key) is not None and r.get(target) in (0, 1)]
    fit_scores = [(-float(r[key]) if invert else float(r[key])) for r in fit_usable]
    # Map benchmark onto a 0-100 scale using development min/max only, then logistic.
    if fit_scores:
        lo, hi = min(fit_scores), max(fit_scores)
        span = hi - lo if hi > lo else 1.0
        scaled_fit = [100.0 * (s - lo) / span for s in fit_scores]
        scaled = [100.0 * (s - lo) / span for s in scores]
    else:
        scaled_fit, scaled = [], []
    coef = fit_logistic(scaled_fit, [int(r[target]) for r in fit_usable]) if fit_usable else None
    probs = [apply_logistic(coef, s) for s in scaled] if coef else None
    return {
        "n": len(usable),
        "roc_auc": roc_auc(scores, labels),
        "average_precision": average_precision(scores, labels),
        "brier": None if probs is None else brier_score(probs, labels),
        "inverted": invert,
    }


def _bucket_table(rows: list[dict[str, Any]], score_key: str, target: str) -> list[dict[str, Any]]:
    out = []
    usable = [r for r in rows if r.get(score_key) is not None and r.get(target) in (0, 1)]
    for name, lo, hi in BUCKETS:
        inside = [r for r in usable if lo <= float(r[score_key]) <= hi]
        labels = [int(r[target]) for r in inside]
        item = {"bucket": name, "lo": lo, "hi": hi, **_rate(labels)}
        out.append(item)
    return out


def _tercile_table(dev_rows: list[dict[str, Any]], test_rows: list[dict[str, Any]], score_key: str, target: str) -> dict[str, Any]:
    dev_scores = sorted(float(r[score_key]) for r in dev_rows if r.get(score_key) is not None)
    if len(dev_scores) < 6:
        return {"available": False, "reason": "too few development scores"}
    t1 = dev_scores[len(dev_scores) // 3]
    t2 = dev_scores[(2 * len(dev_scores)) // 3]
    def assign(score: float) -> str:
        if score <= t1:
            return "low"
        if score <= t2:
            return "mid"
        return "high"
    table = []
    usable = [r for r in test_rows if r.get(score_key) is not None and r.get(target) in (0, 1)]
    for name in ("low", "mid", "high"):
        labels = [int(r[target]) for r in usable if assign(float(r[score_key])) == name]
        table.append({"tercile": name, **_rate(labels)})
    return {"available": True, "cuts_from_development": [t1, t2], "test": table}


def _alarm_stats(rows: list[dict[str, Any]], score_key: str, target: str) -> dict[str, Any]:
    usable = [r for r in rows if r.get(score_key) is not None and r.get(target) in (0, 1)]
    alarms = [r for r in usable if float(r[score_key]) >= ALARM_THRESHOLD]
    hits = [r for r in alarms if int(r[target]) == 1]
    false_alarms = [r for r in alarms if int(r[target]) == 0]
    events = [r for r in usable if int(r[target]) == 1]
    event_hits = [r for r in events if float(r[score_key]) >= ALARM_THRESHOLD]
    return {
        "threshold": ALARM_THRESHOLD,
        "alarm_rate": _rate([1 if float(r[score_key]) >= ALARM_THRESHOLD else 0 for r in usable]),
        "precision": _rate([int(r[target]) for r in alarms]) if alarms else {"n": 0, "events": 0, "rate": None, "wilson95": None},
        "false_alarm_rate": (len(false_alarms) / len(alarms)) if alarms else None,
        "hit_rate": (len(event_hits) / len(events)) if events else None,
        "hit_rate_wilson95": list(wilson_interval(len(event_hits), len(events))) if events else None,
        "n_alarms": len(alarms),
        "n_events": len(events),
        "n_hits": len(hits),
    }


def _lead_times(rows: list[dict[str, Any]], score_key: str, target: str) -> dict[str, Any]:
    usable = [r for r in rows if r.get(score_key) is not None and r.get(target) in (0, 1)]
    by_date = {date.fromisoformat(r["date"]): r for r in usable}
    onsets = []
    prev = 0
    for row in usable:
        y = int(row[target])
        if y == 1 and prev == 0:
            onsets.append(date.fromisoformat(row["date"]))
        prev = y
    leads = []
    misses = 0
    for onset in onsets:
        found = None
        for lag in range(0, LEAD_LOOKBACK_DAYS + 1):
            day = onset - timedelta(days=lag)
            row = by_date.get(day)
            if row and float(row[score_key]) >= ALARM_THRESHOLD:
                found = lag
                break
        if found is None:
            misses += 1
        else:
            leads.append(found)
    return {
        "onsets": len(onsets),
        "detected": len(leads),
        "missed": misses,
        "mean_lead_days": (sum(leads) / len(leads)) if leads else None,
        "median_lead_days": (sorted(leads)[len(leads) // 2] if leads else None),
        "lookback_days": LEAD_LOOKBACK_DAYS,
        "note": "Onset is the first day of a contiguous labeled window. Overlapping labels make onsets fewer than event-days.",
    }


def _attach_benchmarks(row: dict[str, Any], by_date: dict[date, dict[str, Any]], hy: list[tuple[date, float]], origin: date) -> None:
    trail = trailing_closes(by_date, origin, TRAIL_VOL_DAYS)
    row["trail_vol_30d"] = realized_vol(trail) if trail else None
    row["trail_dd_30d"] = trailing_drawdown(by_date, origin, TRAIL_DD_DAYS)
    hy_asof = origin - timedelta(days=FRED_LAG_DAYS)
    hy_now = asof_value(hy, hy_asof)
    row["hy_level"] = None if hy_now is None else hy_now[1]
    hy_prev = asof_value(hy, hy_asof - timedelta(days=HY_CHANGE_OBS + 2))
    # Use the live 5-observation change when enough HY prints exist.
    prints = [value for stamp, value in hy if stamp <= hy_asof]
    if len(prints) >= HY_CHANGE_OBS + 1:
        row["hy_change_5obs"] = prints[-1] - prints[-(HY_CHANGE_OBS + 1)]
    else:
        row["hy_change_5obs"] = None if hy_now is None or hy_prev is None else hy_now[1] - hy_prev[1]


def _split_rows(rows: list[dict[str, Any]], target: str, dev_end: date, test_start: date, test_end: date) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    horizon = target_horizon(target)
    dev, test = [], []
    for row in rows:
        origin = date.fromisoformat(row["date"])
        seg = segment_for(origin, horizon, dev_end, test_start, test_end)
        if row.get(target) not in (0, 1):
            continue
        if seg == "development":
            dev.append(row)
        elif seg == "test":
            test.append(row)
    return dev, test


def evaluate_sample(
    rows: list[dict[str, Any]],
    score_keys: tuple[str, ...],
    dev_end: date,
    test_start: date,
    test_end: date,
) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for target in PRIMARY_TARGETS:
        dev, test = _split_rows(rows, target, dev_end, test_start, test_end)
        target_out: dict[str, Any] = {
            "development_n": len(dev),
            "test_n": len(test),
            "development_event_rate": _rate([int(r[target]) for r in dev]),
            "test_event_rate": _rate([int(r[target]) for r in test]),
            "scores": {},
            "benchmarks": {},
        }
        for key in score_keys:
            target_out["scores"][key] = {
                "development": _score_block(dev, key, target, dev),
                "test": _score_block(test, key, target, dev),
                "test_buckets": _bucket_table(test, key, target),
                "test_terciles": _tercile_table(dev, test, key, target),
                "test_alarms": _alarm_stats(test, key, target),
                "test_lead": _lead_times(test, key, target),
            }
        target_out["benchmarks"] = {
            "trail_vol_30d": {
                "development": _benchmark_block(dev, "trail_vol_30d", target, dev),
                "test": _benchmark_block(test, "trail_vol_30d", target, dev),
            },
            "trail_dd_30d": {
                "development": _benchmark_block(dev, "trail_dd_30d", target, dev, invert=True),
                "test": _benchmark_block(test, "trail_dd_30d", target, dev, invert=True),
            },
            "hy_level": {
                "development": _benchmark_block(dev, "hy_level", target, dev),
                "test": _benchmark_block(test, "hy_level", target, dev),
            },
            "hy_change_5obs": {
                "development": _benchmark_block(dev, "hy_change_5obs", target, dev),
                "test": _benchmark_block(test, "hy_change_5obs", target, dev),
            },
            "constant_base_rate": {
                "development_rate": target_out["development_event_rate"]["rate"],
                "test_brier": None,
            },
        }
        # Constant base-rate Brier on the test set, using the development frequency.
        base = target_out["development_event_rate"]["rate"]
        test_labels = [int(r[target]) for r in test]
        if base is not None and test_labels:
            target_out["benchmarks"]["constant_base_rate"]["test_brier"] = brier_score([base] * len(test_labels), test_labels)
        out[target] = target_out
    return out


def build_published_rows(venue: str = PRIMARY_VENUE) -> list[dict[str, Any]]:
    history = load_published_history()
    ohlc = load_btc_ohlc(venue)
    by_date = index_ohlc(ohlc)
    hy = load_fred("BAMLH0A0HYM2")
    rows = []
    for item in history:
        origin = item["date"]
        labels = label_origin(by_date, hy, origin)
        row = {
            "date": origin.isoformat(),
            "updated_at": item["updated_at"],
            **{key: item.get(key) for key in PUBLISHED_SCORES},
            **{k: labels[k] for k in labels if k != "date"},
        }
        _attach_benchmarks(row, by_date, hy, origin)
        rows.append(row)
    return rows


def build_recon_rows(venue: str = PRIMARY_VENUE) -> list[dict[str, Any]]:
    ohlc = load_btc_ohlc(venue)
    by_date = index_ohlc(ohlc)
    fred = {sid: load_fred(sid) for sid in FRED_IDS}
    hy = fred["BAMLH0A0HYM2"]
    fng = load_fear_greed()
    stables = load_stablecoins()
    rows = []
    day = RECON_DEV_START
    while day <= LAST_COMPLETE_UTC_DAY:
        if day in by_date:
            recon = reconstruct_origin(day, by_date, fred, fng, stables)
            labels = label_origin(by_date, hy, day)
            row = {
                "date": day.isoformat(),
                "vulnerability": recon["partial_vulnerability"],
                "active": recon["partial_active"],
                "equity_rates_divergence": recon["equity_rates_divergence"],
                "usable_vulnerability_weight": recon["usable_vulnerability_weight"],
                **{k: labels[k] for k in labels if k != "date"},
            }
            _attach_benchmarks(row, by_date, hy, day)
            rows.append(row)
        day += timedelta(days=1)
    return rows


def coverage_notes(published: list[dict[str, Any]]) -> dict[str, Any]:
    history = load_published_history()
    days = [r["date"] for r in history]
    missing = []
    if days:
        cursor = days[0]
        have = set(days)
        while cursor <= days[-1]:
            if cursor not in have:
                missing.append(cursor.isoformat())
            cursor += timedelta(days=1)
    vulns = [r["vulnerability"] for r in history]
    actives = [r["active"] for r in history]
    return {
        "published_rows": len(history),
        "first": history[0]["updated_at"] if history else None,
        "last": history[-1]["updated_at"] if history else None,
        "missing_utc_dates": missing,
        "vulnerability_min": min(vulns) if vulns else None,
        "vulnerability_max": max(vulns) if vulns else None,
        "vulnerability_unique": sorted(set(vulns)),
        "active_min": min(actives) if actives else None,
        "active_max": max(actives) if actives else None,
        "scored_published_rows": len(published),
    }


def run() -> dict[str, Any]:
    published = build_published_rows(PRIMARY_VENUE)
    published_bitstamp = build_published_rows(BACKUP_VENUE)
    recon = build_recon_rows(PRIMARY_VENUE)
    recon_ok = [r for r in recon if r.get("vulnerability") is not None]
    return {
        "protocol_id": PROTOCOL_ID,
        "protocol_frozen_on": PROTOCOL_FROZEN_ON.isoformat(),
        "claimed_measure": CLAIMED_MEASURE,
        "claimed_not": CLAIMED_NOT,
        "claimed_horizon": CLAIMED_HORIZON,
        "horizon_statement": HORIZON_STATEMENT,
        "primary_venue": PRIMARY_VENUE,
        "backup_venue": BACKUP_VENUE,
        "last_complete_utc_day": LAST_COMPLETE_UTC_DAY.isoformat(),
        "manifest": load_manifest(),
        "coverage": coverage_notes(published),
        "reconstruction": {
            "rows": len(recon),
            "scored_rows": len(recon_ok),
            "first": recon[0]["date"] if recon else None,
            "last": recon[-1]["date"] if recon else None,
            "note": (
                "Partial reconstruction omits leverage and concentration. "
                "It is not the published index. FRED daily prints are lagged one day. "
                "HY OAS on FRED currently starts 2023-12-31. CPI is unused by the live formula."
            ),
        },
        "published_coinbase": evaluate_sample(
            published, PUBLISHED_SCORES, PUBLISHED_DEV_END, PUBLISHED_TEST_START, PUBLISHED_TEST_END
        ),
        "published_bitstamp": evaluate_sample(
            published_bitstamp, (PRIMARY_SCORE, "active"), PUBLISHED_DEV_END, PUBLISHED_TEST_START, PUBLISHED_TEST_END
        ),
        "reconstruction_coinbase": evaluate_sample(
            recon, ("vulnerability", "active", "equity_rates_divergence"),
            RECON_DEV_END, RECON_TEST_START, RECON_TEST_END,
        ),
        "overlap_note": (
            "Daily origins with 7-day and 30-day forward windows overlap. "
            f"Moving-block bootstrap uses block={BOOTSTRAP_BLOCK_DAYS} days. "
            "Origin counts are not independent sample sizes."
        ),
    }
