"""Field checks for prospective editorial forecast entries.

A live entry is rejected when it lacks a measurable event definition, a fixed
evaluation horizon, a resolution source, or probabilities that do not match the
declared structure. Draft mode reports the same problems without treating them
as a ledger write.
"""

from __future__ import annotations

from typing import Any

from .common import finite, is_utc_timestamp, parse_time

FORECAST_KINDS = {"binary", "mece_categorical"}
CALIBRATION_LABELS = {
    "uncalibrated_judgmental",
    "uncalibrated_model",
    "calibrated",
}
REFERENCE_PRICE_TYPES = {
    "completed_utc_daily_close",
    "intraday_touch",
    "utc_daily_high",
    "utc_daily_low",
}
COMPARISONS = {"gt", "gte", "lt", "lte", "eq"}
WINDOWS = {"any_in_horizon", "all_in_horizon", "horizon_end", "first_qualifying"}
PROB_SUM_TOLERANCE_PCT = 0.51  # integer published percents; 8+26+58+8 = 100
PROB_SUM_TOLERANCE = 0.0051


class ValidationError(ValueError):
    def __init__(self, problems: list[str]):
        self.problems = problems
        super().__init__("; ".join(problems))


def _req(payload: dict[str, Any], key: str, problems: list[str], prefix: str = "") -> Any:
    if key not in payload or payload[key] in (None, "", []):
        problems.append(f"{prefix}missing {key}")
        return None
    return payload[key]


def _check_timestamp(value: Any, key: str, problems: list[str], prefix: str = "") -> None:
    if value in (None, ""):
        problems.append(f"{prefix}missing {key}")
        return
    if not is_utc_timestamp(value):
        problems.append(f"{prefix}{key} must be a UTC ISO 8601 timestamp ending in Z")


def _event_problems(event: Any, prefix: str) -> list[str]:
    problems: list[str] = []
    if not isinstance(event, dict) or not event:
        return [f"{prefix}missing measurable event definition"]
    if "all_of" in event or "any_of" in event:
        key = "all_of" if "all_of" in event else "any_of"
        clauses = event.get(key)
        if not isinstance(clauses, list) or not clauses:
            problems.append(f"{prefix}{key} must be a non-empty list of event clauses")
            return problems
        for i, clause in enumerate(clauses):
            problems.extend(_event_problems(clause, f"{prefix}{key}[{i}]."))
        return problems
    for key in ("source", "product", "reference_price_type", "comparison", "window"):
        if event.get(key) in (None, ""):
            problems.append(f"{prefix}event missing {key}")
    ref = event.get("reference_price_type")
    if ref and ref not in REFERENCE_PRICE_TYPES:
        problems.append(f"{prefix}event reference_price_type {ref!r} is not supported")
    comparison = event.get("comparison")
    if comparison and comparison not in COMPARISONS:
        problems.append(f"{prefix}event comparison {comparison!r} is not supported")
    window = event.get("window")
    if window and window not in WINDOWS:
        problems.append(f"{prefix}event window {window!r} is not supported")
    threshold = finite(event.get("threshold"))
    if threshold is None:
        problems.append(f"{prefix}event missing numeric threshold")
    elif threshold <= 0:
        problems.append(f"{prefix}event threshold must be positive")
    return problems


def _probability_pair(outcome: dict[str, Any], prefix: str, problems: list[str]) -> tuple[float | None, float | None]:
    pct = finite(outcome.get("published_probability_pct"))
    prob = finite(outcome.get("probability"))
    if pct is None and prob is None:
        problems.append(f"{prefix}missing published probability")
        return None, None
    if pct is None and prob is not None:
        pct = prob * 100.0
    if prob is None and pct is not None:
        prob = pct / 100.0
    if pct is not None and not 0.0 <= pct <= 100.0:
        problems.append(f"{prefix}published_probability_pct must be in [0, 100]")
    if prob is not None and not 0.0 <= prob <= 1.0:
        problems.append(f"{prefix}probability must be in [0, 1]")
    if pct is not None and prob is not None and abs(prob * 100.0 - pct) > 0.051:
        problems.append(f"{prefix}probability {prob} does not match published_probability_pct {pct}")
    return pct, prob


def validate_forecast(payload: dict[str, Any], *, prefix: str = "") -> list[str]:
    """Return a list of problems. An empty list means the entry is acceptable."""
    problems: list[str] = []
    if not isinstance(payload, dict):
        return [f"{prefix}forecast payload must be an object"]

    for key in ("forecast_id", "issue_id", "issue_slug", "asset", "forecast_kind", "calibration_label"):
        _req(payload, key, problems, prefix)
    _check_timestamp(payload.get("issued_at"), "issued_at", problems, prefix)
    _check_timestamp(payload.get("research_data_cutoff"), "research_data_cutoff", problems, prefix)

    issued = parse_time(payload.get("issued_at"))
    cutoff = parse_time(payload.get("research_data_cutoff"))
    if issued and cutoff and cutoff > issued:
        problems.append(f"{prefix}research_data_cutoff is after issued_at")

    kind = payload.get("forecast_kind")
    if kind and kind not in FORECAST_KINDS:
        problems.append(f"{prefix}forecast_kind {kind!r} is not supported")
    label = payload.get("calibration_label")
    if label and label not in CALIBRATION_LABELS:
        problems.append(f"{prefix}calibration_label {label!r} is not supported")

    horizon = payload.get("horizon")
    if not isinstance(horizon, dict):
        problems.append(f"{prefix}missing fixed evaluation horizon")
        start = end = None
    else:
        _check_timestamp(horizon.get("start"), "horizon.start", problems, prefix)
        _check_timestamp(horizon.get("end"), "horizon.end", problems, prefix)
        start, end = parse_time(horizon.get("start")), parse_time(horizon.get("end"))
        if start and end and end <= start:
            problems.append(f"{prefix}horizon.end must be after horizon.start")
        if issued and start and start < issued:
            problems.append(f"{prefix}horizon.start is before issued_at; evaluation cannot include already-known closes")

    resolution = payload.get("resolution")
    if not isinstance(resolution, dict):
        problems.append(f"{prefix}missing resolution rule and data source")
    else:
        if not resolution.get("rule"):
            problems.append(f"{prefix}missing resolution rule")
        if not resolution.get("data_source"):
            problems.append(f"{prefix}missing resolution data source")

    outcomes = payload.get("outcomes")
    if not isinstance(outcomes, list) or not outcomes:
        problems.append(f"{prefix}missing outcomes")
        return problems

    exclusive = payload.get("mutually_exclusive")
    exhaustive = payload.get("exhaustive")
    if exclusive not in (True, False):
        problems.append(f"{prefix}mutually_exclusive must be true or false")
    if exhaustive not in (True, False):
        problems.append(f"{prefix}exhaustive must be true or false")

    if kind == "binary" and len(outcomes) != 2:
        problems.append(f"{prefix}binary forecasts must declare exactly two outcomes")
    if kind == "mece_categorical":
        if exclusive is not True or exhaustive is not True:
            problems.append(f"{prefix}mece_categorical forecasts must be mutually exclusive and exhaustive")
        if len(outcomes) < 2:
            problems.append(f"{prefix}mece_categorical forecasts need at least two outcomes")

    seen_ids: set[str] = set()
    pcts: list[float] = []
    probs: list[float] = []
    for i, outcome in enumerate(outcomes):
        op = f"{prefix}outcomes[{i}]."
        if not isinstance(outcome, dict):
            problems.append(f"{op}must be an object")
            continue
        oid = outcome.get("outcome_id")
        if not oid:
            problems.append(f"{op}missing outcome_id")
        elif oid in seen_ids:
            problems.append(f"{op}duplicate outcome_id {oid}")
        else:
            seen_ids.add(oid)
        if not outcome.get("label"):
            problems.append(f"{op}missing label")
        problems.extend(_event_problems(outcome.get("event"), op))
        pct, prob = _probability_pair(outcome, op, problems)
        if pct is not None:
            pcts.append(pct)
        if prob is not None:
            probs.append(prob)

    if kind in ("binary", "mece_categorical") or (exclusive is True and exhaustive is True):
        if pcts and abs(sum(pcts) - 100.0) > PROB_SUM_TOLERANCE_PCT:
            problems.append(
                f"{prefix}mutually exclusive exhaustive probabilities sum to {sum(pcts)}%, not 100%"
            )
        if probs and abs(sum(probs) - 1.0) > PROB_SUM_TOLERANCE:
            problems.append(
                f"{prefix}mutually exclusive exhaustive probabilities sum to {sum(probs)}, not 1"
            )
    elif exclusive is True and exhaustive is False and pcts and sum(pcts) - 100.0 > PROB_SUM_TOLERANCE_PCT:
        problems.append(f"{prefix}mutually exclusive probabilities sum to {sum(pcts)}%, which exceeds 100%")

    return problems


def validate_or_raise(payload: dict[str, Any]) -> None:
    problems = validate_forecast(payload)
    if problems:
        raise ValidationError(problems)


def validate_correction(payload: dict[str, Any], original: dict[str, Any]) -> list[str]:
    problems: list[str] = []
    if not payload.get("forecast_id"):
        problems.append("correction missing forecast_id")
    if not payload.get("reason"):
        problems.append("correction missing reason")
    replacement = payload.get("replacement")
    if not isinstance(replacement, dict):
        problems.append("correction missing replacement payload")
        return problems
    problems.extend(validate_forecast(replacement, prefix="replacement."))
    if replacement.get("forecast_id") != original.get("forecast_id"):
        problems.append("correction cannot change forecast_id")
    if replacement.get("issue_id") != original.get("issue_id"):
        problems.append("correction cannot change issue_id")
    if replacement.get("issued_at") != original.get("issued_at"):
        problems.append("correction cannot change issued_at")
    orig_weights = [_published_weight(o) for o in original.get("outcomes") or []]
    new_weights = [_published_weight(o) for o in replacement.get("outcomes") or []]
    reason = str(payload.get("reason") or "")
    if orig_weights != new_weights and "recording_error_vs_published_issue" not in reason:
        problems.append(
            "correction cannot change published probabilities unless reason includes "
            "recording_error_vs_published_issue"
        )
    return problems


def _published_weight(outcome: dict[str, Any]) -> tuple[Any, Any]:
    return (outcome.get("published_probability_pct"), outcome.get("probability"))


def validate_issue_timing(payload: dict[str, Any], recorded_at: Any) -> list[str]:
    """A live issue record must be written before the evaluation horizon ends."""
    problems: list[str] = []
    recorded = parse_time(recorded_at)
    issued = parse_time(payload.get("issued_at"))
    horizon = payload.get("horizon") if isinstance(payload.get("horizon"), dict) else {}
    end = parse_time(horizon.get("end"))
    if recorded is None:
        problems.append("issue recorded_at must be a UTC ISO 8601 timestamp")
        return problems
    if issued and recorded < issued:
        problems.append("issue recorded_at is before issued_at")
    if end and recorded > end:
        problems.append("issue recorded_at is after horizon.end; late records are not prospective")
    return problems


FLAGGABLE_PROBLEM_MARKERS = (
    "missing fixed evaluation horizon",
    "missing horizon.start",
    "missing horizon.end",
    "horizon.start must be a utc iso 8601 timestamp",
    "horizon.end must be a utc iso 8601 timestamp",
    "missing measurable event definition",
    "event missing",
    "missing resolution rule and data source",
    "missing resolution rule",
    "missing resolution data source",
)


def is_flaggable_problem(problem: str) -> bool:
    """True when a live-entry problem is a missing event, horizon, or resolution source.

    Those drafts are recorded as flagged/unscorable. Other schema failures stay fatal.
    """
    text = problem.lower()
    return any(marker in text for marker in FLAGGABLE_PROBLEM_MARKERS)


def classify_forecast_problems(problems: list[str]) -> tuple[list[str], list[str]]:
    flaggable = [p for p in problems if is_flaggable_problem(p)]
    fatal = [p for p in problems if not is_flaggable_problem(p)]
    return flaggable, fatal


def validate_flagged(payload: dict[str, Any]) -> list[str]:
    """A flagged record quotes the published forecast and does not invent conditions."""
    problems: list[str] = []
    if not isinstance(payload, dict):
        return ["flagged payload must be an object"]
    for key in ("forecast_id", "issue_id", "issue_slug"):
        if not payload.get(key):
            problems.append(f"flagged record missing {key}")
    flags = payload.get("flags")
    if not isinstance(flags, list) or not flags:
        problems.append("flagged record missing flags")
    status = payload.get("status")
    if status not in {"flagged", "unscorable"}:
        problems.append("flagged record status must be flagged or unscorable")
    if payload.get("counted_as_correct") is True:
        problems.append("flagged records must never count as correct")
    if payload.get("scores"):
        problems.append("flagged records must not carry scores")
    if payload.get("outcome_id"):
        problems.append("flagged records must not assign an outcome")
    freeze = payload.get("freeze_at") or payload.get("issued_at")
    _check_timestamp(freeze, "freeze_at", problems)
    submitted = payload.get("submitted")
    if isinstance(submitted, dict):
        # The submitted draft is stored as published. Invented horizon timestamps
        # would show up as a complete valid forecast, which a flagged row must not be.
        if not validate_forecast(submitted) and payload.get("extraction") != "html_flag_only":
            problems.append("flagged record stores a forecast that already validates; record it as an issue instead")
    return problems


def validate_resolution(payload: dict[str, Any], forecast: dict[str, Any]) -> list[str]:
    problems: list[str] = []
    if payload.get("forecast_id") != forecast.get("forecast_id"):
        problems.append("resolution forecast_id does not match")
    _check_timestamp(payload.get("resolved_at"), "resolved_at", problems)
    status = payload.get("status")
    if status not in {"resolved", "pending", "unscorable", "data_gap"}:
        problems.append("resolution status must be resolved, pending, unscorable, or data_gap")
    if status == "resolved":
        oid = payload.get("outcome_id")
        known = {o.get("outcome_id") for o in forecast.get("outcomes") or []}
        if oid not in known:
            problems.append("resolved outcome_id is not one of the published outcomes")
        if not payload.get("evidence"):
            problems.append("resolved entry missing evidence")
        scores = payload.get("scores")
        if not isinstance(scores, dict):
            problems.append("resolved entry missing scores")
    if status in {"pending", "unscorable", "data_gap"} and payload.get("counted_as_correct") is True:
        problems.append("pending or unscorable entries must never count as correct")
    return problems
