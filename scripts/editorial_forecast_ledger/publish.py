"""Record prospective editorial forecasts when a newsletter issue is published.

Historical issues listed in historical-issue-ids.json are never backfilled.
Missing horizons or measurable events are flagged and stored as unscorable.
Invalid or duplicate entries fail closed. Existing ledger lines are never rewritten.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .common import (
    HISTORICAL_ISSUE_IDS_PATH,
    ISSUES_DIR,
    LEDGER_OPENED_AT,
    LEDGER_PATH,
    PUBLIC_LEDGER_PATH,
    finite,
    iso,
    is_utc_timestamp,
    parse_time,
    read_json,
)
from .export import export_public
from .ledger import LedgerIntegrityError, append, fold, load, verify_append_only
from .legacy import extract_issue
from .schema import classify_forecast_problems, validate_flagged, validate_forecast, validate_issue_timing
from .validate import validate_issue_html

MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
}


class PublishLedgerError(RuntimeError):
    """Fatal publish-time ledger error. The publisher must fail closed."""


def load_historical_issue_ids(path: Path = HISTORICAL_ISSUE_IDS_PATH) -> set[str]:
    if not path.exists():
        raise PublishLedgerError(f"missing historical issue id list: {path}")
    data = read_json(path)
    ids = data.get("issue_ids")
    if not isinstance(ids, list) or not ids:
        raise PublishLedgerError("historical-issue-ids.json must list issue_ids")
    return {str(item) for item in ids}


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def normalize_recorded_at(value: Any) -> str | None:
    """Ledger recorded_at is stored at whole-second UTC. Compare on that clock."""
    parsed = parse_time(value)
    if parsed is None:
        return None
    return iso(parsed)


def parse_freeze_from_html(html: str) -> str | None:
    """Read a published freeze clock. Does not invent a timestamp.

    URL query strings often contain ISO dates that are not the issue freeze.
    Prefer an explicit freeze_at attribute or an As-of UTC clock in the prose.
    """
    attr = re.search(r"""(?:freeze_at|data-freeze-at)\s*=\s*["'](\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z)["']""", html)
    if attr:
        return attr.group(1)
    prose = re.sub(r"https?://[^\s\"']+", " ", html)
    iso = re.search(r"freeze(?:_at| time)?[^0-9]{0,40}(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z)", prose, flags=re.I)
    if iso:
        return iso.group(1)
    match = re.search(
        r"(?:As of|Freeze)[^.]{0,120}?"
        r"(\d{1,2})\s+(January|February|March|April|May|June|July|August|September|"
        r"October|November|December)\s+(\d{4}).{0,80}?(\d{1,2}):(\d{2})(?::(\d{2}))?\s*UTC",
        prose,
        flags=re.I | re.S,
    )
    if not match:
        match = re.search(
            r"(\d{1,2})\s+(January|February|March|April|May|June|July|August|September|"
            r"October|November|December)\s+(\d{4}).{0,80}?(\d{1,2}):(\d{2})(?::(\d{2}))?\s*UTC",
            prose,
            flags=re.I | re.S,
        )
    if not match:
        return None
    day = int(match.group(1))
    month = MONTHS[match.group(2).lower()]
    year = int(match.group(3))
    hour = int(match.group(4))
    minute = int(match.group(5))
    second = int(match.group(6) or 0)
    try:
        stamp = datetime(year, month, day, hour, minute, second, tzinfo=timezone.utc)
    except ValueError:
        return None
    return _iso(stamp)


def _load_issue_files(issues_dir: Path, issue_id: str) -> tuple[dict[str, Any], str]:
    meta_path = issues_dir / f"{issue_id}.json"
    body_path = issues_dir / f"{issue_id}.body.html"
    if not meta_path.exists():
        raise PublishLedgerError(f"missing issue metadata: {meta_path.name}")
    if not body_path.exists():
        raise PublishLedgerError(f"missing issue body: {body_path.name}")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    if not isinstance(meta, dict):
        raise PublishLedgerError(f"{meta_path.name} must be a JSON object")
    return meta, body_path.read_text(encoding="utf-8")


def require_numeric_probabilities(forecast: dict[str, Any], *, prefix: str = "") -> None:
    """Refuse missing or non-numeric published probabilities. Fail closed."""
    outcomes = forecast.get("outcomes")
    if not isinstance(outcomes, list) or not outcomes:
        raise PublishLedgerError(f"{prefix}missing outcomes with numeric probabilities")
    for i, outcome in enumerate(outcomes):
        op = f"{prefix}outcomes[{i}]"
        if not isinstance(outcome, dict):
            raise PublishLedgerError(f"{op} must be an object with a numeric probability")
        pct = outcome.get("published_probability_pct")
        prob = outcome.get("probability")
        if pct is None and prob is None:
            raise PublishLedgerError(f"{op} missing numeric probability")
        if pct is not None and finite(pct) is None:
            raise PublishLedgerError(f"{op} published_probability_pct is not numeric")
        if prob is not None and finite(prob) is None:
            raise PublishLedgerError(f"{op} probability is not numeric")


def refuse_sidecar_probability_gaps(issues_dir: Path = ISSUES_DIR) -> None:
    """Publisher guard: every structured sidecar outcome needs a numeric probability."""
    if not issues_dir.exists():
        return
    for sidecar in sorted(issues_dir.glob("*.forecasts.json")):
        raw = json.loads(sidecar.read_text(encoding="utf-8"))
        if isinstance(raw, dict) and "forecasts" in raw:
            forecasts = raw["forecasts"]
        else:
            forecasts = raw
        if not isinstance(forecasts, list):
            raise PublishLedgerError(f"{sidecar.name}: structured editorial forecasts must be a list")
        for i, item in enumerate(forecasts):
            if not isinstance(item, dict):
                raise PublishLedgerError(f"{sidecar.name}: forecasts[{i}] must be an object")
            fid = item.get("forecast_id") or f"forecasts[{i}]"
            require_numeric_probabilities(item, prefix=f"{sidecar.name}: {fid}: ")


def load_structured_forecasts(issues_dir: Path, issue_id: str, meta: dict[str, Any]) -> tuple[list[dict[str, Any]] | None, dict[str, Any]]:
    """Return structured forecasts if the issue supplied them, else None."""
    sidecar = issues_dir / f"{issue_id}.forecasts.json"
    envelope: dict[str, Any] = {}
    raw: Any = None
    if sidecar.exists():
        raw = json.loads(sidecar.read_text(encoding="utf-8"))
    elif "editorial_forecasts" in meta:
        raw = meta.get("editorial_forecasts")
        envelope = {k: meta[k] for k in ("freeze_at", "issued_at", "research_data_cutoff") if k in meta}
    else:
        return None, envelope

    if isinstance(raw, dict) and "forecasts" in raw:
        envelope = {
            **envelope,
            **{
                k: raw[k]
                for k in (
                    "freeze_at",
                    "issued_at",
                    "research_data_cutoff",
                    "forecast_recorded_at",
                    "data_used_through",
                )
                if k in raw
            },
        }
        raw = raw["forecasts"]
    if not isinstance(raw, list):
        raise PublishLedgerError(f"{issue_id}: structured editorial forecasts must be a list")
    forecasts = []
    for i, item in enumerate(raw):
        if not isinstance(item, dict):
            raise PublishLedgerError(f"{issue_id}: forecasts[{i}] must be an object")
        forecasts.append(item)
    return forecasts, envelope


def resolve_freeze_timestamp(meta: dict[str, Any], html: str, envelope: dict[str, Any]) -> str:
    for source in (envelope, meta):
        for key in ("freeze_at", "issued_at"):
            value = source.get(key)
            if is_utc_timestamp(value):
                normalized = normalize_recorded_at(value)
                if normalized:
                    return normalized
    parsed = parse_freeze_from_html(html)
    if parsed:
        return parsed
    raise PublishLedgerError(
        f"{meta.get('id')}: missing freeze timestamp; record freeze_at as a UTC ISO 8601 time ending in Z"
    )


def _recorded_ids(records: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {}
    for rec in records:
        if rec["type"] not in {"issue", "flagged"}:
            continue
        fid = rec["payload"].get("forecast_id")
        if not fid:
            raise PublishLedgerError(f"seq {rec['seq']}: recorded forecast is missing forecast_id")
        if fid in found:
            raise PublishLedgerError(f"duplicate forecast id {fid} already in the ledger")
        found[fid] = rec
    return found


def _issue_already_recorded(records: list[dict[str, Any]], issue_id: str) -> list[dict[str, Any]]:
    return [
        rec for rec in records
        if rec["type"] in {"issue", "flagged"} and rec["payload"].get("issue_id") == issue_id
    ]


def _default_forecast_id(issue_id: str, index: int) -> str:
    return f"ED-{issue_id}-{index + 1}"


def _bind_issue_fields(payload: dict[str, Any], issue_id: str, freeze_at: str) -> dict[str, Any]:
    bound = dict(payload)
    if bound.get("issue_id") and bound["issue_id"] != issue_id:
        raise PublishLedgerError(
            f"{issue_id}: forecast {bound.get('forecast_id')} names issue_id {bound['issue_id']}"
        )
    if bound.get("issue_slug") and bound["issue_slug"] != issue_id:
        raise PublishLedgerError(
            f"{issue_id}: forecast {bound.get('forecast_id')} names issue_slug {bound['issue_slug']}"
        )
    bound.setdefault("issue_id", issue_id)
    bound.setdefault("issue_slug", issue_id)
    if not bound.get("issued_at"):
        bound["issued_at"] = freeze_at
    if not bound.get("research_data_cutoff"):
        bound["research_data_cutoff"] = freeze_at
    bound["freeze_at"] = freeze_at
    return bound


def resolve_forecast_recorded_at(payload: dict[str, Any], envelope: dict[str, Any], freeze_at: str) -> str:
    """Ledger recorded_at is the forecast's real recording clock, not a backdated freeze."""
    for source in (payload, envelope):
        for key in ("forecast_recorded_at", "issued_at"):
            value = source.get(key)
            if is_utc_timestamp(value):
                normalized = normalize_recorded_at(value)
                if normalized:
                    return normalized
    return freeze_at


def validate_forecast_publish_clocks(
    payload: dict[str, Any],
    *,
    freeze_at: str,
    recorded_at: str,
    envelope: dict[str, Any] | None = None,
) -> list[str]:
    """Fail closed when issuance or the data cutoff is backdated or ahead of the write."""
    problems: list[str] = []
    envelope = envelope or {}
    freeze = parse_time(freeze_at)
    issued = parse_time(payload.get("issued_at"))
    cutoff = parse_time(payload.get("research_data_cutoff"))
    recorded = parse_time(recorded_at)
    data_used = parse_time(payload.get("data_used_through") or envelope.get("data_used_through"))

    if issued is None:
        problems.append("issued_at must be a UTC ISO 8601 timestamp")
    if cutoff is None:
        problems.append("research_data_cutoff must be a UTC ISO 8601 timestamp")
    if recorded is None:
        problems.append("recorded_at must be a UTC ISO 8601 timestamp")
    if freeze is None:
        problems.append("freeze_at must be a UTC ISO 8601 timestamp")
    if problems:
        return problems

    if issued < freeze:
        problems.append("issued_at is before the issue freeze")
    if cutoff > issued:
        problems.append("research_data_cutoff is after issued_at")
    if issued > recorded:
        problems.append("issued_at is after the ledger write time")
    if cutoff > recorded:
        problems.append("research_data_cutoff is after the ledger write time")
    if recorded < freeze:
        problems.append("recorded_at is before the issue freeze")
    if data_used is not None:
        if cutoff < data_used:
            problems.append("research_data_cutoff is before the data actually used")
        if issued < data_used:
            problems.append("issued_at is before the data actually used")
    return problems


def _flagged_payload(
    *,
    forecast_id: str,
    issue_id: str,
    freeze_at: str,
    flags: list[str],
    submitted: dict[str, Any] | None = None,
    extracted: dict[str, Any] | None = None,
    extraction: str,
) -> dict[str, Any]:
    payload = {
        "forecast_id": forecast_id,
        "issue_id": issue_id,
        "issue_slug": issue_id,
        "issued_at": freeze_at,
        "freeze_at": freeze_at,
        "status": "flagged",
        "unscorable": True,
        "counted_as_correct": False,
        "flags": flags,
        "extraction": extraction,
    }
    if submitted is not None:
        payload["submitted"] = submitted
    if extracted is not None:
        payload["extracted_forecasts"] = extracted.get("extracted_forecasts") or []
        payload["horizon_quotes"] = extracted.get("horizon_quotes") or []
        payload["flag_only_problems"] = flags
    return payload


def plan_issue_records(
    issue_id: str,
    *,
    issues_dir: Path = ISSUES_DIR,
    historical_ids: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Return planned ledger writes for one issue. Does not write."""
    historical = historical_ids if historical_ids is not None else load_historical_issue_ids()
    if issue_id in historical:
        return []

    meta, html = _load_issue_files(issues_dir, issue_id)
    structured, envelope = load_structured_forecasts(issues_dir, issue_id, meta)
    extracted = extract_issue(issue_id, html)
    html_problems = validate_issue_html(html)
    has_quantitative = bool(extracted.get("extracted_forecasts")) or (
        html_problems and html_problems != ["no quantitative editorial forecast found in the draft"]
    )

    if structured is None and not has_quantitative:
        return []

    freeze_at = resolve_freeze_timestamp(meta, html, envelope)
    freeze_at = normalize_recorded_at(freeze_at) or freeze_at
    freeze_dt = parse_time(freeze_at)
    opened = parse_time(LEDGER_OPENED_AT)
    if freeze_dt is None:
        raise PublishLedgerError(f"{issue_id}: freeze timestamp is not parseable")
    if opened and freeze_dt < opened:
        raise PublishLedgerError(
            f"{issue_id}: freeze {freeze_at} is before the ledger opened; historical issues are not backfilled"
        )

    planned: list[dict[str, Any]] = []
    if structured is not None:
        if not structured:
            raise PublishLedgerError(f"{issue_id}: structured editorial forecasts list is empty")
        seen: set[str] = set()
        for i, item in enumerate(structured):
            forecast_id = item.get("forecast_id") or _default_forecast_id(issue_id, i)
            if forecast_id in seen:
                raise PublishLedgerError(f"{issue_id}: duplicate forecast_id {forecast_id} in the issue draft")
            seen.add(forecast_id)
            bound = _bind_issue_fields({**item, "forecast_id": forecast_id}, issue_id, freeze_at)
            if not bound.get("forecast_recorded_at") and envelope.get("forecast_recorded_at"):
                bound["forecast_recorded_at"] = envelope["forecast_recorded_at"]
            if not bound.get("data_used_through") and envelope.get("data_used_through"):
                bound["data_used_through"] = envelope["data_used_through"]
            recorded_at = resolve_forecast_recorded_at(bound, envelope, freeze_at)
            require_numeric_probabilities(bound, prefix=f"{issue_id}: forecast {forecast_id}: ")
            problems = validate_forecast(bound)
            flaggable, fatal = classify_forecast_problems(problems)
            clocks = validate_forecast_publish_clocks(
                bound, freeze_at=freeze_at, recorded_at=recorded_at, envelope=envelope
            )
            if clocks:
                raise PublishLedgerError(f"{issue_id}: forecast {forecast_id} clocks: " + "; ".join(clocks))
            if fatal:
                raise PublishLedgerError(f"{issue_id}: invalid forecast {forecast_id}: " + "; ".join(fatal))
            timing = validate_issue_timing(bound, recorded_at)
            if timing:
                raise PublishLedgerError(f"{issue_id}: forecast {forecast_id} timing: " + "; ".join(timing))
            if flaggable:
                payload = _flagged_payload(
                    forecast_id=forecast_id,
                    issue_id=issue_id,
                    freeze_at=freeze_at,
                    flags=flaggable,
                    submitted=bound,
                    extraction="structured_flag_only",
                )
                flagged_problems = validate_flagged(payload)
                if flagged_problems:
                    raise PublishLedgerError(
                        f"{issue_id}: flagged forecast {forecast_id}: " + "; ".join(flagged_problems)
                    )
                planned.append({"type": "flagged", "recorded_at": recorded_at, "payload": payload})
            else:
                planned.append({"type": "issue", "recorded_at": recorded_at, "payload": bound})
        return planned

    flags = list(html_problems)
    if not flags:
        flags = [
            "quantitative forecast lacks a structured measurable event and fixed evaluation horizon"
        ]
    forecast_id = _default_forecast_id(issue_id, 0)
    payload = _flagged_payload(
        forecast_id=forecast_id,
        issue_id=issue_id,
        freeze_at=freeze_at,
        flags=flags,
        extracted=extracted,
        extraction="html_flag_only",
    )
    flagged_problems = validate_flagged(payload)
    if flagged_problems:
        raise PublishLedgerError(f"{issue_id}: flagged extract: " + "; ".join(flagged_problems))
    planned.append({"type": "flagged", "recorded_at": freeze_at, "payload": payload})
    return planned


def record_published_issues(
    *,
    issues_dir: Path = ISSUES_DIR,
    ledger_path: Path = LEDGER_PATH,
    public_path: Path = PUBLIC_LEDGER_PATH,
    historical_path: Path = HISTORICAL_ISSUE_IDS_PATH,
    dry_run: bool = False,
    issue_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Append prospective records for new issues. Never rewrites existing lines."""
    historical = load_historical_issue_ids(historical_path)
    before = ledger_path.read_text(encoding="utf-8") if ledger_path.exists() else ""
    records = load(ledger_path)
    known = _recorded_ids(records)
    ids = issue_ids or sorted(p.stem for p in issues_dir.glob("*.json") if not p.name.endswith(".forecasts.json"))

    planned: list[dict[str, Any]] = []
    skipped_historical: list[str] = []
    skipped_existing: list[str] = []

    for issue_id in ids:
        if issue_id in historical:
            skipped_historical.append(issue_id)
            continue
        existing = _issue_already_recorded(records, issue_id)
        issue_plan = plan_issue_records(issue_id, issues_dir=issues_dir, historical_ids=historical)
        if existing:
            existing_ids = [rec["payload"].get("forecast_id") for rec in existing]
            planned_ids = [item["payload"].get("forecast_id") for item in issue_plan]
            if existing_ids != planned_ids:
                raise PublishLedgerError(
                    f"{issue_id}: ledger already has forecasts {existing_ids}; refusing to rewrite or add a different set"
                )
            for rec, item in zip(existing, issue_plan):
                if (
                    rec["type"] != item["type"]
                    or rec["payload"] != item["payload"]
                    or normalize_recorded_at(rec["recorded_at"]) != normalize_recorded_at(item["recorded_at"])
                ):
                    raise PublishLedgerError(
                        f"{issue_id}: recorded forecast {rec['payload'].get('forecast_id')} "
                        "does not match the published draft or freeze timestamp; "
                        "refusing to rewrite history"
                    )
            skipped_existing.append(issue_id)
            continue
        for item in issue_plan:
            fid = item["payload"]["forecast_id"]
            if fid in known:
                raise PublishLedgerError(f"duplicate forecast id {fid}")
            known[fid] = item
        planned.extend(issue_plan)

    result = {
        "dry_run": dry_run,
        "planned": planned,
        "written": 0,
        "skipped_historical": skipped_historical,
        "skipped_existing": skipped_existing,
        "ledger_path": str(ledger_path),
    }
    if dry_run or not planned:
        return result

    for item in planned:
        recorded_at = parse_time(item["recorded_at"])
        if recorded_at is None:
            raise PublishLedgerError("planned record is missing recorded_at")
        append(ledger_path, item["type"], item["payload"], recorded_at)

    after = ledger_path.read_text(encoding="utf-8")
    if not verify_append_only(before, after):
        raise LedgerIntegrityError("ledger write was not append-only")
    load(ledger_path)
    fold(load(ledger_path))
    export_public(ledger_path, public_path)
    result["written"] = len(planned)
    return result
