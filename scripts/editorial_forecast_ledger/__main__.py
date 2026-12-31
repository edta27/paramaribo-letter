"""Editorial forecast ledger tools.

    python3 -m editorial_forecast_ledger verify
    python3 -m editorial_forecast_ledger validate [--flag-only] [--draft PATH]
    python3 -m editorial_forecast_ledger record-issues [--dry-run]
    python3 -m editorial_forecast_ledger resolve --prices PATH [--now ISO] [--write] [--dry-run]
    python3 -m editorial_forecast_ledger score
    python3 -m editorial_forecast_ledger export
    python3 -m editorial_forecast_ledger extract-legacy
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .common import LEDGER_PATH, PUBLIC_LEDGER_PATH, parse_time, utcnow
from .export import export_public
from .ledger import LedgerIntegrityError, fold, load
from .legacy import write_register
from .prices import load_price_file
from .resolve import resolve_open
from .publish import PublishLedgerError, record_published_issues
from .resolve_write import ResolveWriteError, write_resolutions
from .schema import (
    validate_correction,
    validate_flagged,
    validate_forecast,
    validate_issue_timing,
    validate_resolution,
)
from .scoring import summarize
from .validate import load_draft, validate_draft_payload


def cmd_verify(args: argparse.Namespace) -> int:
    try:
        records = load(Path(args.ledger))
        state = fold(records)
    except (LedgerIntegrityError, json.JSONDecodeError, KeyError) as exc:
        print(f"integrity error: {exc}", file=sys.stderr)
        return 1
    problems = []
    for rec in records:
        if rec["type"] == "issue":
            problems.extend(f"seq {rec['seq']}: {p}" for p in validate_forecast(rec["payload"]))
            problems.extend(f"seq {rec['seq']}: {p}" for p in validate_issue_timing(rec["payload"], rec["recorded_at"]))
        elif rec["type"] == "correction":
            original = None
            for prev in records:
                if prev["type"] == "issue" and prev["payload"].get("forecast_id") == rec["payload"].get("forecast_id"):
                    original = prev["payload"]
            if original is None:
                problems.append(f"seq {rec['seq']}: correction without original issue")
            else:
                problems.extend(f"seq {rec['seq']}: {p}" for p in validate_correction(rec["payload"], original))
        elif rec["type"] == "flagged":
            problems.extend(f"seq {rec['seq']}: {p}" for p in validate_flagged(rec["payload"]))
        elif rec["type"] == "resolution":
            fid = rec["payload"].get("forecast_id")
            forecast = state.get(fid, {}).get("forecast")
            if forecast:
                problems.extend(f"seq {rec['seq']}: {p}" for p in validate_resolution(rec["payload"], forecast))
            else:
                problems.append(f"seq {rec['seq']}: resolution for unknown or flagged forecast {fid}")
    print(f"records {len(records)} issued {len(state)} problems {len(problems)}")
    for item in problems:
        print(item)
    return 1 if problems else 0


def cmd_validate(args: argparse.Namespace) -> int:
    if args.draft:
        problems = validate_draft_payload(load_draft(Path(args.draft)))
    else:
        return cmd_verify(args)
    mode = "flag" if args.flag_only else "reject"
    print(f"{mode} problems {len(problems)}")
    for item in problems:
        print(item)
    if args.flag_only:
        return 0
    return 1 if problems else 0


def _public_export_path(ledger_path: Path) -> Path:
    if ledger_path.resolve() == LEDGER_PATH.resolve():
        return PUBLIC_LEDGER_PATH
    return ledger_path.with_name(ledger_path.stem + ".public.json")


def cmd_record_issues(args: argparse.Namespace) -> int:
    ledger_path = Path(args.ledger)
    try:
        result = record_published_issues(
            ledger_path=ledger_path,
            public_path=_public_export_path(ledger_path),
            dry_run=args.dry_run,
        )
    except (PublishLedgerError, LedgerIntegrityError, json.JSONDecodeError) as exc:
        print(f"record-issues failed: {exc}", file=sys.stderr)
        return 1
    mode = "dry-run" if args.dry_run else "write"
    print(
        f"{mode} planned {len(result['planned'])} written {result['written']} "
        f"historical_skipped {len(result['skipped_historical'])} "
        f"existing_skipped {len(result['skipped_existing'])}"
    )
    for item in result["planned"]:
        print(f"{item['type']} {item['payload'].get('forecast_id')} freeze {item['recorded_at']}")
        if item["type"] == "flagged":
            for flag in item["payload"].get("flags") or []:
                print(f"  flag: {flag}")
    return 0


def cmd_resolve(args: argparse.Namespace) -> int:
    prices = load_price_file(Path(args.prices))
    now = parse_time(args.now) if args.now else utcnow()
    if now is None:
        print("invalid --now", file=sys.stderr)
        return 1
    product = prices.get("product") or prices.get("asset") or "BTC-USD"
    price_map = {product: prices, prices.get("asset", "BTC"): prices}
    if args.write or args.dry_run:
        try:
            ledger_path = Path(args.ledger)
            result = write_resolutions(
                ledger_path=ledger_path,
                public_path=_public_export_path(ledger_path),
                prices_by_product=price_map,
                now=now,
                dry_run=args.dry_run or not args.write,
                export=not args.no_export,
            )
        except (ResolveWriteError, LedgerIntegrityError, json.JSONDecodeError, KeyError) as exc:
            print(f"resolve failed: {exc}", file=sys.stderr)
            return 1
        print(json.dumps(result["planned"], indent=2))
        print(f"{'dry-run' if result['dry_run'] else 'wrote'} {result['written']} resolutions")
        return 0
    records = load(Path(args.ledger))
    state = fold(records)
    payloads = resolve_open(state, price_map, now)
    print(json.dumps(payloads, indent=2))
    return 0


def cmd_score(args: argparse.Namespace) -> int:
    state = fold(load(Path(args.ledger)))
    rows = []
    for item in state.values():
        res = item.get("resolution") or {"status": "pending"}
        rows.append({"status": res.get("status") or "pending", "scores": res.get("scores")})
    for rec in load(Path(args.ledger)):
        if rec.get("type") == "flagged":
            rows.append({"status": "unscorable", "scores": None})
    print(json.dumps(summarize(rows), indent=2))
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    payload = export_public()
    print(f"exported {payload['entries']} records head {payload['head_hash']}")
    return 0


def cmd_extract_legacy(args: argparse.Namespace) -> int:
    data = write_register()
    print(f"legacy issues {data['issue_count']} extracted {data['issues_with_extracted_forecasts']}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Editorial forecast ledger")
    parser.add_argument("--ledger", default=str(LEDGER_PATH))
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("verify")
    p_val = sub.add_parser("validate")
    p_val.add_argument("--flag-only", action="store_true")
    p_val.add_argument("--draft")
    p_rec = sub.add_parser("record-issues")
    p_rec.add_argument("--dry-run", action="store_true")
    p_res = sub.add_parser("resolve")
    p_res.add_argument("--prices", required=True)
    p_res.add_argument("--now")
    p_res.add_argument("--write", action="store_true")
    p_res.add_argument("--dry-run", action="store_true")
    p_res.add_argument("--no-export", action="store_true")
    sub.add_parser("score")
    sub.add_parser("export")
    sub.add_parser("extract-legacy")

    args = parser.parse_args(argv)
    commands = {
        "verify": cmd_verify,
        "validate": cmd_validate,
        "record-issues": cmd_record_issues,
        "resolve": cmd_resolve,
        "score": cmd_score,
        "export": cmd_export,
        "extract-legacy": cmd_extract_legacy,
    }
    return commands[args.cmd](args)


if __name__ == "__main__":
    raise SystemExit(main())
