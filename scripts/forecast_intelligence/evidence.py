"""A. Evidence Verification Engine.

Grades every observation for source credibility, freshness, independent corroboration,
duplicate or correlated signals, and whether it is a fact, a derived value, an interpretation
or a hypothesis. Missing values stay missing; nothing here fills a gap.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from typing import Any, Iterable, Sequence

from .common import Observation, iso, parse_time, pearson

# Credibility tiers describe the kind of source, not whether we like the number.
#   A  primary official statistics or their official distributor (FRED, Fed, Treasury, BEA)
#   B  direct venue, protocol or established data-vendor feed (OKX, Coin Metrics, Solana RPC)
#   C  aggregator that re-publishes other venues (CoinGecko, CoinPaprika, CoinMarketCap, DefiLlama)
#   D  manually transcribed research file or secondary dataset with a stated caveat
#   H  hypothesis or scenario register: never counted as evidence
TIER_RANK = {"A": 4, "B": 3, "C": 2, "D": 1, "H": 0, "E": 0}

SOURCES: dict[str, dict[str, Any]] = {
    "fred": {"label": "Federal Reserve Economic Data (FRED)", "url": "https://fred.stlouisfed.org/", "tier": "A",
             "type": "official distributor", "upstream": []},
    "coinmetrics": {"label": "Coin Metrics Community API", "url": "https://docs.coinmetrics.io/api/v4/", "tier": "B",
                    "type": "data vendor (reference rate)", "upstream": []},
    "okx": {"label": "OKX public market data", "url": "https://www.okx.com/docs-v5/en/", "tier": "B",
            "type": "single venue", "upstream": []},
    "solana_rpc": {"label": "Solana JSON-RPC (mainnet-beta)", "url": "https://solana.com/docs/rpc", "tier": "B",
                   "type": "chain state", "upstream": []},
    "coingecko": {"label": "CoinGecko public API", "url": "https://www.coingecko.com/en/api", "tier": "C",
                  "type": "aggregator", "upstream": ["okx"]},
    "coinpaprika": {"label": "CoinPaprika (via Emily snapshot)", "url": "https://api.coinpaprika.com/", "tier": "C",
                    "type": "aggregator", "upstream": ["okx"]},
    "alternative_me": {"label": "Alternative.me Fear & Greed (via Emily)", "url": "https://alternative.me/crypto/fear-and-greed-index/",
                       "tier": "C", "type": "composite sentiment index", "upstream": []},
    "cmc_derivatives": {"label": "CoinMarketCap derivatives (via Emily)", "url": "https://coinmarketcap.com/charts/derivatives/",
                        "tier": "C", "type": "aggregator", "upstream": ["okx"]},
    "cmc_treasuries": {"label": "CoinMarketCap treasuries (via Emily)", "url": "https://coinmarketcap.com/charts/bitcoin-treasuries/",
                       "tier": "D", "type": "secondary dataset with AI-sourcing caveat", "upstream": []},
    "defillama": {"label": "DefiLlama stablecoins (via Emily)", "url": "https://defillama.com/stablecoins", "tier": "C",
                  "type": "aggregator", "upstream": []},
    "emily_engine": {"label": "Emily automated meters", "url": "https://www.paramariboletter.com/emily", "tier": "C",
                     "type": "derived index", "upstream": ["coinpaprika", "okx", "fred", "defillama", "cmc_derivatives"]},
    "farside_manual": {"label": "Farside ETF flows (manual research CSV)", "url": "https://farside.co.uk/btc/", "tier": "D",
                       "type": "manual transcription", "upstream": []},
    "wef": {"label": "World Economic Forum Global Risks Report 2026", "url": "https://www.weforum.org/publications/global-risks-report-2026/",
            "tier": "B", "type": "institutional survey (annual context)", "upstream": []},
    "repo_hypothesis": {"label": "Paramaribo hypothesis register", "url": None, "tier": "H",
                        "type": "registered hypothesis", "upstream": []},
    "fi_engine": {"label": "Forecast Intelligence engine (derived)", "url": None, "tier": "C",
                  "type": "derived value", "upstream": []},
}

# (fresh_hours, delayed_hours). Beyond delayed_hours a value is stale.
FRESHNESS = {
    "crypto_24x7": (36, 72),
    "daily_trading": (100, 170),
    "daily_lagged": (240, 408),
    "weekly": (240, 408),
    "monthly": (24 * 75, 24 * 120),
    "monthly_lagged": (24 * 110, 24 * 170),
    "annual": (24 * 400, 24 * 550),
    "manual": (24 * 7, 24 * 14),
}

# Corroboration tolerance by metric: list of (max time gap in hours, relative tolerance).
# Daily closes use the same BTC tolerance as live prices. The metrics stay separate so a
# completed UTC close is never scored against a later intraday print.
CORROBORATION_RULES: dict[str, list[tuple[float, float]]] = {
    "btc_price_usd": [(12, 0.03), (36, 0.06)],
    "btc_daily_close_usd": [(12, 0.03), (36, 0.06)],
    "pengu_price_usd": [(12, 0.06), (36, 0.12)],
    "pengu_daily_close_usd": [(12, 0.06), (36, 0.12)],
    "default": [(48, 0.05)],
}


def source(source_id: str) -> dict[str, Any]:
    return SOURCES.get(source_id, {"label": source_id, "url": None, "tier": "D", "type": "unregistered", "upstream": []})


def independent(source_a: str, source_b: str) -> str:
    """'independent', 'partial' (one republishes the other) or 'same'."""
    if source_a == source_b:
        return "same"
    a, b = source(source_a), source(source_b)
    if source_b in a.get("upstream", []) or source_a in b.get("upstream", []):
        return "partial"
    if set(a.get("upstream", [])) & set(b.get("upstream", [])):
        return "partial"
    return "independent"


def freshness(obs: Observation, now: datetime) -> tuple[str, float | None]:
    """Return (status, age_hours). Status: fresh, delayed, stale, missing, unknown_time, static."""
    if obs.value is None:
        return "missing", None
    if obs.kind == "hypothesis":
        return "static", None
    if obs.cadence == "static":
        return "static", None
    observed = parse_time(obs.observed_at)
    if observed is None:
        return "unknown_time", None
    age = (now - observed).total_seconds() / 3600.0
    if age < -1:
        return "future_dated", age
    fresh_h, delayed_h = FRESHNESS.get(obs.cadence, FRESHNESS["daily_trading"])
    if age <= fresh_h:
        return "fresh", age
    if age <= delayed_h:
        return "delayed", age
    return "stale", age


def corroborate(observations: Sequence[Observation]) -> dict[str, dict[str, Any]]:
    """Compare observations of the same metric from different sources."""
    by_metric: dict[str, list[Observation]] = defaultdict(list)
    for obs in observations:
        if obs.kind in ("observation",) and obs.value is not None:
            by_metric[obs.metric].append(obs)
    out: dict[str, dict[str, Any]] = {}
    for metric, items in by_metric.items():
        if len(items) < 2:
            out[metric] = {"status": "single_source", "sources": [items[0].source_id], "comparisons": []}
            continue
        rules = CORROBORATION_RULES.get(metric, CORROBORATION_RULES["default"])
        comparisons = []
        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                a, b = items[i], items[j]
                relation = independent(a.source_id, b.source_id)
                if relation == "same":
                    continue
                ta, tb = parse_time(a.observed_at), parse_time(b.observed_at)
                gap = abs((ta - tb).total_seconds()) / 3600.0 if ta and tb else None
                tol = None
                if gap is not None:
                    for max_gap, rel in rules:
                        if gap <= max_gap:
                            tol = rel
                            break
                if tol is None:
                    comparisons.append({"a": a.id, "b": b.id, "relation": relation, "gap_hours": gap,
                                        "result": "not_comparable", "reason": "observation times too far apart"})
                    continue
                base = max(abs(a.value), abs(b.value), 1e-12)
                divergence = abs(a.value - b.value) / base
                comparisons.append({
                    "a": a.id, "b": b.id, "relation": relation, "gap_hours": round(gap, 2),
                    "divergence": round(divergence, 5), "tolerance": tol,
                    "result": "agree" if divergence <= tol else "conflict",
                })
        comparable = [c for c in comparisons if c["result"] in ("agree", "conflict")]
        if not comparable:
            status = "single_source" if not comparisons else "not_comparable"
        elif any(c["result"] == "conflict" for c in comparable):
            status = "conflict"
        elif any(c["relation"] == "independent" for c in comparable):
            status = "corroborated"
        else:
            status = "partially_corroborated"
        out[metric] = {"status": status, "sources": sorted({o.source_id for o in items}), "comparisons": comparisons}
    return out


def correlated_pairs(series: dict[str, Sequence[tuple[str, float]]], threshold: float = 0.8,
                     min_obs: int = 20) -> list[dict[str, Any]]:
    """Flag signals whose day-to-day changes move together, so they are not double counted."""
    diffs: dict[str, dict[str, float]] = {}
    for name, rows in series.items():
        ordered = sorted((d, v) for d, v in rows if v is not None)
        diffs[name] = {ordered[i][0]: ordered[i][1] - ordered[i - 1][1] for i in range(1, len(ordered))}
    names = sorted(diffs)
    pairs = []
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            a, b = diffs[names[i]], diffs[names[j]]
            common = sorted(set(a) & set(b))
            if len(common) < min_obs:
                continue
            rho = pearson([a[d] for d in common], [b[d] for d in common])
            if rho is not None and abs(rho) >= threshold:
                pairs.append({"a": names[i], "b": names[j], "correlation": round(rho, 3), "observations": len(common),
                              "treatment": "count once: weight shared inside one evidence family"})
    return pairs


def check_statements(statements: Iterable[dict[str, Any]], records: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Interpretations must cite live observations. Hypotheses cannot support a conclusion."""
    results = []
    for statement in statements:
        cites = statement.get("cites") or []
        problems = []
        if not cites:
            problems.append("unsupported: cites no evidence")
        for cid in cites:
            rec = records.get(cid)
            if rec is None:
                problems.append(f"cites unknown record {cid}")
            elif rec["kind"] == "hypothesis":
                problems.append(f"cites hypothesis {cid} as evidence")
            elif rec["freshness"] == "missing":
                problems.append(f"cites missing value {cid}")
            elif rec["freshness"] == "stale":
                problems.append(f"rests on stale evidence {cid}")
            elif rec.get("corroboration") == "conflict":
                problems.append(f"rests on conflicting evidence {cid}")
        results.append({
            "id": statement.get("id"), "text": statement.get("text"), "kind": statement.get("kind", "interpretation"),
            "cites": cites, "status": "supported" if not problems else "flagged", "problems": problems,
        })
    return results


def classify(record: dict[str, Any]) -> str:
    if record["kind"] == "hypothesis":
        return "hypothesis (not evidence)"
    if record["freshness"] == "missing":
        return "missing"
    if record["kind"] == "derived":
        return "derived from observations"
    if record["kind"] == "interpretation":
        return "interpretation"
    if record.get("corroboration") == "conflict":
        return "conflicting observation"
    if record["freshness"] == "stale":
        return "stale observation"
    if record["tier"] in ("A", "B") or record.get("corroboration") == "corroborated":
        return "verified observation"
    return "single-source observation"


def verify(observations: Sequence[Observation], now: datetime,
           series_for_correlation: dict[str, Sequence[tuple[str, float]]] | None = None,
           statements: Iterable[dict[str, Any]] = ()) -> dict[str, Any]:
    corroboration = corroborate(observations)
    records: dict[str, dict[str, Any]] = {}
    for obs in observations:
        src = source(obs.source_id)
        status, age = freshness(obs, now)
        corr = corroboration.get(obs.metric, {}).get("status") if obs.kind == "observation" else None
        flags = []
        if status in ("stale", "missing", "unknown_time", "future_dated"):
            flags.append(status)
        if corr == "conflict":
            flags.append("conflict")
        if obs.kind == "derived" and not obs.derived_from:
            flags.append("derived value without inputs")
        tier = "H" if obs.kind == "hypothesis" else src["tier"]
        record = obs.to_dict()
        record.update({
            "tier": tier,
            "source_label": src["label"],
            "source_url": obs.url or src.get("url"),
            "freshness": status,
            "age_hours": round(age, 1) if age is not None else None,
            "corroboration": corr,
            "flags": flags,
        })
        record["classification"] = classify(record)
        records[obs.id] = record

    # Derived values inherit the weakest freshness of their inputs.
    for rec in records.values():
        if rec["kind"] == "derived" and rec["derived_from"]:
            inputs = [records.get(i) for i in rec["derived_from"]]
            if any(i is None or i["freshness"] == "missing" for i in inputs):
                rec["flags"].append("input missing")
            if any(i is not None and i["freshness"] == "stale" for i in inputs):
                rec["flags"].append("input stale")
                if rec["freshness"] == "fresh":
                    rec["freshness"] = "stale"
                    rec["classification"] = classify(rec)

    required = [r for r in records.values() if r.get("required")]
    usable_required = [r for r in required if r["freshness"] in ("fresh", "delayed") and r["corroboration"] != "conflict"]
    share = len(usable_required) / len(required) if required else 0.0
    grade = "A" if share >= 0.9 else "B" if share >= 0.75 else "C" if share >= 0.5 else "D"
    if any(r["corroboration"] == "conflict" for r in required) and grade in ("A", "B"):
        grade = "C"

    families: dict[str, list[str]] = defaultdict(list)
    for rec in records.values():
        if rec.get("family"):
            families[rec["family"]].append(rec["id"])

    counts: dict[str, int] = defaultdict(int)
    for rec in records.values():
        counts[rec["classification"]] += 1

    return {
        "generated_at": iso(now),
        "data_quality": grade,
        "required_usable_share": round(share, 3),
        "counts": dict(counts),
        "records": sorted(records.values(), key=lambda r: (r["family"] or "~", r["id"])),
        "corroboration": corroboration,
        "conflicts": [m for m, c in corroboration.items() if c["status"] == "conflict"],
        "missing": sorted(r["id"] for r in records.values() if r["freshness"] == "missing"),
        "stale": sorted(r["id"] for r in records.values() if r["freshness"] == "stale"),
        "correlated": correlated_pairs(series_for_correlation or {}),
        "families": {k: sorted(v) for k, v in families.items()},
        "statements": check_statements(statements, records),
    }


def record_index(report: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {r["id"]: r for r in report["records"]}


def _reference_comparisons(report: dict[str, Any], rec: dict[str, Any]) -> list[dict[str, Any]]:
    metric = rec.get("metric")
    block = (report.get("corroboration") or {}).get(metric) or {}
    records = record_index(report)
    details = []
    for comparison in block.get("comparisons") or []:
        left, right = records.get(comparison.get("a"), {}), records.get(comparison.get("b"), {})
        details.append({
            "a": comparison.get("a"), "b": comparison.get("b"),
            "a_value": left.get("value"), "b_value": right.get("value"),
            "a_observed_at": left.get("observed_at"), "b_observed_at": right.get("observed_at"),
            "gap_hours": comparison.get("gap_hours"), "divergence": comparison.get("divergence"),
            "tolerance": comparison.get("tolerance"), "result": comparison.get("result"),
            "relation": comparison.get("relation"),
        })
    return details


def _conflict_reason(record_id: str, rec: dict[str, Any], comparisons: list[dict[str, Any]]) -> str:
    parts = [f"{record_id} conflicts with another source"]
    for item in comparisons:
        if item.get("result") != "conflict":
            continue
        parts.append(
            f"{item['a']}={item['a_value']} @ {item['a_observed_at']} vs "
            f"{item['b']}={item['b_value']} @ {item['b_observed_at']}: "
            f"divergence {item['divergence']} > tolerance {item['tolerance']} "
            f"(gap {item['gap_hours']}h)"
        )
    if rec.get("value") is not None:
        parts.append(f"{record_id} value {rec['value']} observed_at {rec.get('observed_at')}")
    return "; ".join(parts)


def reference_check(report: dict[str, Any], record_id: str, *, require_peer: bool = False) -> dict[str, Any]:
    """Controller gate: a forecast reference price must exist, be fresh and not conflict.

    require_peer keeps the BTC daily-close gate fail-closed when the independent same-day
    close is missing or not comparable. Live/intraday prices are a different metric and
    cannot clear or poison this check.
    """
    rec = record_index(report).get(record_id)
    if rec is None:
        return {"ok": False, "reason": f"{record_id} is not in the evidence packet"}
    comparisons = _reference_comparisons(report, rec)
    payload = {
        "record_id": record_id,
        "value": rec.get("value"),
        "observed_at": rec.get("observed_at"),
        "freshness": rec.get("freshness"),
        "age_hours": rec.get("age_hours"),
        "corroboration": rec.get("corroboration"),
        "metric": rec.get("metric"),
        "comparisons": comparisons,
    }
    if rec["freshness"] != "fresh":
        return {**payload, "ok": False, "reason": f"{record_id} is {rec['freshness']}"}
    if rec["corroboration"] == "conflict":
        return {**payload, "ok": False, "reason": _conflict_reason(record_id, rec, comparisons)}
    if require_peer and rec.get("corroboration") not in ("corroborated", "partially_corroborated"):
        status = rec.get("corroboration") or "single source"
        return {**payload, "ok": False,
                "reason": f"{record_id} has no comparable same-day daily close ({status})"}
    return {**payload, "ok": True,
            "reason": f"{record_id} fresh ({rec['age_hours']}h) · {rec['corroboration'] or 'single source'}"}
