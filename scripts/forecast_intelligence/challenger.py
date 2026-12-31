"""E. Independent Challenger.

Independence is a design property here, not a name:
  * this module imports only the shared utilities (no regime, forecast, Controller or liquidity code);
  * it receives a frozen copy of the evidence packet and the Controller's draft, never the
    Controller's intermediate reasoning;
  * it runs its own alternative model (a state-conditional analog that keeps drift and up/down
    asymmetry, scaled by a 30-day realized volatility instead of EWMA), so a shared bug in the
    published models does not silently pass through.
It always returns at least one steelman counter-case; it has no code path that simply agrees.
"""

from __future__ import annotations

import math
from typing import Any

from .common import iso, parse_day, percentile, stdev, utcnow

BEARISH_STATES = {"liquidity_contraction", "credit_deterioration", "forced_deleveraging", "capitulation", "valuation_deterioration"}
BULLISH_STATES = {"speculative_expansion", "recovery", "accumulation"}


def _vol30(lp: list[float], i: int) -> float | None:
    if i < 31:
        return None
    rets = [lp[k] - lp[k - 1] for k in range(i - 29, i + 1)]
    return stdev(rets)


def analog_model(series: list[list[Any]], bucket_halfwidth: float = 0.10, min_gap_days: int = 30) -> dict[str, Any]:
    """Windows whose start had a drawdown from the running ATH within ±bucket of today's drawdown."""
    prices = [float(p) for _, p in series]
    days = [parse_day(d) for d, _ in series]
    if len(prices) < 400:
        return {"available": False, "reason": "series too short"}
    lp = [math.log(p) for p in prices]
    ath, dd = [], []
    run = 0.0
    for p in prices:
        run = max(run, p)
        ath.append(run)
        dd.append(p / run - 1.0)
    t = len(prices) - 1
    target = dd[t]
    sig_now = _vol30(lp, t)
    return {"available": sig_now is not None, "lp": lp, "dd": dd, "days": days, "t": t, "target": target,
            "sig_now": sig_now, "half": bucket_halfwidth, "min_gap": min_gap_days}


def analog_touch(model: dict[str, Any], ratio: float, h: int) -> dict[str, Any]:
    lp, dd, days, t = model["lp"], model["dd"], model["days"], model["t"]
    lo, hi = model["target"] - model["half"], model["target"] + model["half"]
    x = math.log(ratio) / model["sig_now"]
    starts, hits = [], 0
    for i in range(31, t - h + 1):
        if not lo <= dd[i] <= hi:
            continue
        s = _vol30(lp, i)
        if not s:
            continue
        starts.append(i)
        path = [(lp[i + k] - lp[i]) / s for k in range(1, h + 1)]
        if (x < 0 and min(path) <= x) or (x > 0 and max(path) >= x):
            hits += 1
    episodes = 0
    last = None
    for i in starts:
        if last is None or (days[i] - days[last]).days > model["min_gap"]:
            episodes += 1
        last = i
    return {"probability": hits / len(starts) if starts else None, "windows": len(starts), "episodes": episodes,
            "drawdown_bucket": [round(lo * 100, 1), round(hi * 100, 1)]}


def _direction(draft: dict[str, Any]) -> str:
    primary = (draft.get("thesis") or {}).get("primary_regime")
    if primary in BEARISH_STATES:
        return "bearish"
    if primary in BULLISH_STATES:
        return "bullish"
    return "neutral"


def contrary_signals(direction: str, ind: dict[str, Any]) -> list[dict[str, Any]]:
    def has(k: str) -> bool:
        return ind.get(k) is not None
    out = []
    if direction in ("bearish", "neutral"):
        if has("fear_greed") and ind["fear_greed"] <= 20:
            out.append({"id": "emily:sentiment", "text": f"Sentiment is already at Extreme Fear ({ind['fear_greed']}); crowded pessimism has preceded relief rallies."})
        if has("mvrv") and ind["mvrv"] <= 1.1:
            out.append({"id": "coinmetrics:mvrv", "text": f"MVRV {ind['mvrv']:.2f}: price near or below the network realized-price proxy, a zone that has marked late-cycle value before."})
        if has("funding_pct") and ind["funding_pct"] < 0:
            out.append({"id": "emily:funding", "text": f"Cross-venue funding is negative ({ind['funding_pct']:+.4f}%/8h): shorts pay longs, which raises squeeze risk."})
        if has("oi_change_7d_pct") and ind["oi_change_7d_pct"] <= -15:
            out.append({"id": "emily:oi", "text": f"Open interest fell {abs(ind['oi_change_7d_pct']):.0f}% in 7 days: much of the forced selling may already be done."})
        if has("stablecoin_7d_pct") and ind["stablecoin_7d_pct"] > 0:
            out.append({"id": "emily:stablecoins", "text": f"Stablecoin supply grew {ind['stablecoin_7d_pct']:+.2f}% in 7 days: dry powder is not leaving the system."})
        if has("rsi14") and ind["rsi14"] <= 30:
            out.append({"id": "fi:rsi14", "text": f"RSI(14) {ind['rsi14']:.0f} is oversold."})
    if direction in ("bullish", "neutral"):
        if has("fear_greed") and ind["fear_greed"] >= 75:
            out.append({"id": "emily:sentiment", "text": f"Sentiment at Greed ({ind['fear_greed']}): optimism is crowded."})
        if has("funding_pct") and ind["funding_pct"] > 0.03:
            out.append({"id": "emily:funding", "text": f"Funding {ind['funding_pct']:+.4f}%/8h: leveraged longs are paying up."})
        if has("mvrv") and ind["mvrv"] >= 2.5:
            out.append({"id": "coinmetrics:mvrv", "text": f"MVRV {ind['mvrv']:.2f}: holders sit on large unrealized gains."})
        if has("liquidity_tightness") and ind["liquidity_tightness"] >= 60:
            out.append({"id": "fi:liquidity", "text": f"Liquidity-tightness index {ind['liquidity_tightness']}: the funding backdrop is restrictive."})
        if has("credit_velocity") and ind["credit_velocity"] >= 40:
            out.append({"id": "fi:credit", "text": f"Credit and funding stress velocity {ind['credit_velocity']}: spreads are moving the wrong way."})
        if has("rsi14") and ind["rsi14"] >= 70:
            out.append({"id": "fi:rsi14", "text": f"RSI(14) {ind['rsi14']:.0f} is overbought."})
    return out


def review(packet: dict[str, Any], draft: dict[str, Any]) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []

    def add(category: str, severity: str, challenge: str, evidence: list[str], alternative: str, fails_if: str) -> None:
        findings.append({"id": f"CH-{len(findings) + 1:02d}", "category": category, "severity": severity,
                         "challenge": challenge, "evidence": evidence, "alternative": alternative, "would_fail_if": fails_if})

    ind = packet.get("indicators") or {}
    direction = _direction(draft)
    ref = draft.get("reference_check") or {}

    # 1. Data integrity.
    stale_required = packet.get("stale_required") or []
    if not ref.get("ok", False):
        add("data_integrity", "high", "The reference price did not pass verification, so no forecast can be anchored to it.",
            [ref.get("reason", "reference check missing")], "Withhold new forecasts until the reference price is fresh and uncontested.",
            "Any forecast issued now would be scored against a price the desk could not verify.")
    if stale_required:
        add("data_integrity", "medium", "Some required evidence is stale or missing.", stale_required[:8],
            "Treat conclusions that rest on these inputs as provisional.", "The stale inputs have moved materially since their last observation.")

    # 2. Contradictory evidence and 3. confirmation bias.
    contrary = contrary_signals(direction, ind)
    if contrary:
        add("contradictory_evidence", "medium", f"Evidence that cuts against the {direction} reading exists and must stay visible.",
            [c["text"] for c in contrary], "Hold the contrary case beside the thesis instead of averaging it away.",
            "These signals resolve in their own direction (for example, a squeeze from negative funding).")
    cited = set((draft.get("thesis") or {}).get("evidence_ids") or [])
    if contrary and not cited & {c["id"] for c in contrary}:
        add("confirmation_bias", "medium", "The draft thesis cites only evidence that agrees with it.",
            [f"Cited: {', '.join(sorted(cited)) or 'nothing'}", f"Contrary items available: {len(contrary)}"],
            "Cite at least the strongest contrary observation in the assessment.", "The ignored evidence turns out to be the leading signal.")

    # 4. Historical analogies.
    cycle = packet.get("cycle") or {}
    stats = cycle.get("stats") or {}
    cur = cycle.get("current") or {}
    n_cycles = stats.get("completed_cycles")
    if n_cycles is not None:
        ev = [f"Completed cycle bears in the data: {n_cycles}."]
        days = (stats.get("days_peak_to_trough") or {})
        if cur.get("days_since_peak") is not None and days.get("max") is not None:
            ev.append(f"Current cycle: {cur['days_since_peak']} days since the peak; longest completed peak-to-trough: {days['max']} days.")
            if cur["days_since_peak"] > days["max"]:
                ev.append("The calendar analog has already failed for this cycle: the trough has not been confirmed inside any prior interval.")
        dd = stats.get("drawdown_pct") or {}
        if dd:
            ev.append(f"Completed cycle drawdowns ranged from {dd.get('shallowest')}% to {dd.get('deepest')}%; this cycle's deepest close so far is {cur.get('max_drawdown_pct')}%.")
        for note in packet.get("structural_notes") or []:
            ev.append(note)
        add("historical_analogy", "medium", "Cycle analogs are too few and the market structure has changed.", ev,
            "Use analog depths and dates as descriptive markers only; never as a clock or a floor.",
            "Treating the analog range as a boundary when the current cycle has already broken the timing pattern.")

    # 5. Unsupported assumptions.
    weak = [a for a in draft.get("assumptions") or [] if a.get("basis") == "assumption"]
    if weak:
        add("unsupported_assumption", "low", "The models rest on assumptions that are not tested by today's evidence.",
            [f"{a['text']}" for a in weak], "Show these assumptions beside every probability.",
            "Volatility regime changes or drift reappears inside the forecast window.")

    # 6. Alternative model and 7. excessive bias.
    model = analog_model(packet.get("series") or [])
    alternatives = []
    if model.get("available"):
        for e in draft.get("events") or []:
            a = analog_touch(model, e["level_ratio"], e["horizon_days"])
            if a["probability"] is None:
                continue
            gap = a["probability"] - e["probability"]
            alternatives.append({"event_key": e["event_key"], "draft": e["probability"], "analog": a["probability"],
                                 "gap": gap, "windows": a["windows"], "episodes": a["episodes"], "bucket": a["drawdown_bucket"]})
        material = [x for x in alternatives if abs(x["gap"]) >= 0.10]
        if material:
            worst = max(material, key=lambda x: abs(x["gap"]))
            sev = "high" if abs(worst["gap"]) >= 0.25 and worst["episodes"] >= 5 else "medium"
            add("alternative_model", sev,
                "A state-conditional analog model disagrees materially with the published ensemble.",
                [f"{x['event_key']}: ensemble {x['draft']:.0%} vs analog {x['analog']:.0%} ({x['windows']} windows, {x['episodes']} episodes, drawdown bucket {x['bucket'][0]}% to {x['bucket'][1]}%)"
                 for x in sorted(material, key=lambda x: -abs(x["gap"]))[:6]],
                "Record the disagreement beside the forecast. The analog keeps drift and asymmetry that the published models remove.",
                "The analog sample is dominated by one or two historical episodes.")
        down = [x for x in alternatives if x["event_key"].endswith("-below-80-90d")]
        up = [x for x in alternatives if x["event_key"].endswith("-above-120-90d")]
        if down and up and up[0]["analog"] > 0 and down[0]["draft"] > 0:
            draft_skew = down[0]["draft"] / max(up[0]["draft"], 1e-6)
            analog_skew = down[0]["analog"] / max(up[0]["analog"], 1e-6)
            if draft_skew > 1.5 * analog_skew:
                add("excessive_bias", "medium", "The draft is more bearish than comparable historical states.",
                    [f"Draft down/up ratio {draft_skew:.2f} vs analog {analog_skew:.2f}"],
                    "Check whether the bearish tilt rests on evidence or on mood.", "Downside follows through as the draft implies.")
            elif analog_skew > 1.5 * draft_skew:
                add("excessive_bias", "medium", "The draft is less bearish than comparable historical states.",
                    [f"Draft down/up ratio {draft_skew:.2f} vs analog {analog_skew:.2f}"],
                    "Check whether symmetric models understate downside skew in this state.", "Prices recover symmetrically.")

    # 8. Failure conditions (always).
    add("failure_conditions", "info", "Conditions under which the published forecasts fail.", [
        "Realized volatility doubles inside the window: every price range is too narrow and touch probabilities too low.",
        "A liquidity cascade (liquidations, ETF outflows and depth loss together) compresses weeks of movement into days.",
        "A policy or geopolitical shock outside the evidence packet changes the regime.",
        "The Coin Metrics reference series is revised or interrupted, delaying resolution.",
    ], "Watch the invalidation list; any one of these voids the scenario bands.", "—")

    # 9. Steelman counter-thesis (always).
    rally = (stats.get("relief_rallies") or {})
    if direction == "bearish":
        text = "The bear case may already be priced. " + (
            f"Completed bear markets contained {rally.get('count')} relief rallies of 20% or more (median gain {rally.get('median_gain_pct', 0):.0f}%)."
            if rally.get("count") else "Relief rallies are common inside bear markets.")
    elif direction == "bullish":
        text = "Recoveries fail when liquidity and credit do not confirm; a reclaim without broad participation has reversed before."
    else:
        text = "An uncertain reading can hide a coming volatility expansion; range assumptions break suddenly."
    add("counter_thesis", "info", "Steelman of the opposite view.", [text] + [c["text"] for c in contrary[:2]],
        "Keep this case on the page next to the base scenario.", "The opposite view is right.")

    counts: dict[str, int] = {}
    for f in findings:
        counts[f["severity"]] = counts.get(f["severity"], 0) + 1
    return {
        "review_id": f"CR-{(packet.get('as_of') or iso(utcnow()))[:10]}-{packet.get('asset', 'X')}",
        "generated_at": iso(utcnow()),
        "asset": packet.get("asset"),
        "thesis_direction_challenged": direction,
        "independence": {
            "imports": "shared utilities only",
            "inputs": "frozen evidence packet and Controller draft (no intermediate reasoning)",
            "own_model": "state-conditional analog (keeps drift and asymmetry, 30-day realized-vol scaling)",
        },
        "findings": findings,
        "alternatives": alternatives,
        "severity_counts": counts,
        "verdict": ("Material challenges recorded" if counts.get("high") or counts.get("medium")
                    else "No material challenge found after all checks; counter-thesis still recorded"),
    }
