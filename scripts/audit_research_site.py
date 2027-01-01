#!/usr/bin/env python3
"""Read-only research, site, editorial and growth readiness audit.

No network calls, forecast resolutions, publication, or data mutation.
Run from any working directory; output is a disposable CI artifact.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / "public"
SITE = "https://www.paramariboletter.com"


def audit():
    findings = []
    metrics = {}

    def add(area, level, message):
        findings.append({"area": area, "level": level, "message": message})

    def load_json(path, area):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            add(area, "error", f"{path.relative_to(ROOT)}: {exc}")
            return None

    # Existing public JSON exports are authoritative; never rewrite them here.
    fi = load_json(PUBLIC / "forecast-intelligence.json", "data")
    ledger = load_json(PUBLIC / "forecast-ledger.json", "forecast")
    if isinstance(fi, dict):
        for key in ("schema_version", "model_version", "generated_at", "mode"):
            if not fi.get(key):
                add("data", "error", f"forecast-intelligence.json missing {key}")
        try:
            generated = datetime.fromisoformat(fi["generated_at"].replace("Z", "+00:00"))
            age_hours = (datetime.now(timezone.utc) - generated).total_seconds() / 3600
            metrics["research_age_hours"] = round(age_hours, 1)
            if age_hours > 72:
                add("data", "warning", "Research export is over 72 hours old; verify scheduled refresh.")
        except (ValueError, KeyError, TypeError):
            add("data", "error", "Research generated_at is invalid.")
    if isinstance(ledger, dict):
        records = ledger.get("records")
        if not isinstance(records, list):
            add("forecast", "error", "Ledger export records must be an array.")
        else:
            metrics["ledger_events"] = len(records)
            metrics["ledger_event_types"] = dict(Counter(str(r.get("type")) for r in records if isinstance(r, dict)))
            if ledger.get("entries") != len(records):
                add("forecast", "error", "Ledger entries count disagrees with records length.")
            if records and ledger.get("head_hash") != records[-1].get("hash"):
                add("forecast", "error", "Ledger head_hash does not match final record.")
            issued, resolved = set(), set()
            for i, rec in enumerate(records, 1):
                if not isinstance(rec, dict) or rec.get("seq") != i:
                    add("forecast", "error", f"Ledger event {i} has invalid sequence.")
                    continue
                payload = rec.get("payload")
                if not isinstance(payload, dict):
                    add("forecast", "error", f"Ledger event {i} has no payload.")
                    continue
                fid = payload.get("forecast_id")
                if rec.get("type") in ("issue", "revision") and fid:
                    if fid in issued:
                        add("forecast", "error", f"Duplicate forecast ID: {fid}")
                    issued.add(fid)
                if rec.get("type") == "resolution" and fid:
                    resolved.add(fid)
            unknown = resolved - issued
            if unknown:
                add("forecast", "error", f"{len(unknown)} resolutions refer to unknown forecasts.")
            metrics["forecast_issued"] = len(issued)
            metrics["forecast_resolved"] = len(issued & resolved)
            metrics["forecast_unresolved"] = len(issued - resolved)
            add("forecast", "info", "Resolution counts are ledger events, not a claim of verified market outcomes or model accuracy.")
    if isinstance(fi, dict) and isinstance(ledger, dict):
        if fi.get("generated_at") != ledger.get("generated_at"):
            add("data", "warning", "Research and ledger exports have different generated_at timestamps.")

    # SEO: static metadata and sitemap coverage, not a claim of Google indexing.
    try:
        sitemap = ET.parse(PUBLIC / "sitemap.xml")
        ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        urls = [x.text or "" for x in sitemap.findall(".//s:loc", ns)]
        metrics["sitemap_urls"] = len(urls)
        if len(urls) != len(set(urls)):
            add("seo", "error", "Sitemap contains duplicate URLs.")
        for url in urls:
            if not url.startswith(SITE + "/"):
                add("seo", "warning", f"Sitemap URL outside canonical domain: {url}")
        for slug in (
            "forecast-intelligence",
            "research-standards",
            "charts",
            "topics",
            "agents",
            "emily",
            "cases",
            "desk",
            "btc-pengu-forecast-audit",
            "controller-tail-risk-oos",
            "emily-vulnerability-index-eval",
            "research-data",
        ):
            if SITE + "/" + slug not in urls:
                add("seo", "warning", f"Sitemap missing /{slug}.")
        catalog = load_json(PUBLIC / "catalog.json", "editorial")
        if isinstance(catalog, list):
            missing_issues = [
                row.get("id")
                for row in catalog
                if isinstance(row, dict) and f"{SITE}/issue?id={row.get('id')}" not in urls
            ]
            if missing_issues:
                add("seo", "error", f"Sitemap missing {len(missing_issues)} catalog issue URLs.")
    except (OSError, ET.ParseError) as exc:
        add("seo", "error", f"Sitemap unreadable: {exc}")
    for name in ("index", "forecast-intelligence", "research-standards", "charts"):
        path = PUBLIC / (name + ".html")
        try:
            html = path.read_text(encoding="utf-8")
        except OSError:
            add("seo", "error", f"Missing {path.name}")
            continue
        for pattern, label in ((r'<title>[^<]+</title>', "title"),
                               (r'<meta name="description" content="[^"]+"', "description"),
                               (r'<link rel="canonical" href="[^"]+"', "canonical")):
            if not re.search(pattern, html, re.IGNORECASE):
                add("seo", "warning", f"{path.name} missing {label}.")
    try:
        robots = (PUBLIC / "robots.txt").read_text(encoding="utf-8")
        if SITE + "/sitemap.xml" not in robots:
            add("seo", "warning", "robots.txt does not reference canonical sitemap.")
    except OSError:
        add("seo", "error", "Missing robots.txt")
    for name in ("forecast-intelligence.json", "forecast-ledger.json",
                 "editorial-forecast-ledger.json", "editorial-forecast-legacy-register.json",
                 "llms.txt"):
        if not (PUBLIC / name).exists():
            add("machine-readable", "error", f"Missing public/{name}")
    llms_path = PUBLIC / "llms.txt"
    if llms_path.exists():
        llms = llms_path.read_text(encoding="utf-8")
        if "https://www.paramariboletter.com/" not in llms:
            add("machine-readable", "error", "llms.txt does not use the canonical host.")
        if "vercel.app" in llms:
            add("machine-readable", "error", "llms.txt still names a vercel.app host.")
        catalog = load_json(PUBLIC / "catalog.json", "editorial")
        if isinstance(catalog, list) and catalog:
            latest = catalog[0].get("id")
            if latest and f"{SITE}/issue?id={latest}" not in llms:
                add("machine-readable", "error", "llms.txt is missing the latest catalog issue.")
    add("machine-readable", "info", "Existing JSON exports remain the source of truth; no duplicate API or schema is generated.")

    # Editorial and contradiction preflight: flag only mechanical inconsistencies.
    catalog = load_json(PUBLIC / "catalog.json", "editorial")
    if isinstance(catalog, list):
        metrics["catalog_issues"] = len(catalog)
        ids = [row.get("id") for row in catalog if isinstance(row, dict)]
        if len(ids) != len(set(ids)):
            add("editorial", "error", "Catalog contains duplicate issue IDs.")
        for row in catalog[:3]:
            if not isinstance(row, dict):
                add("editorial", "error", "Catalog entry is not an object.")
                continue
            for field in ("id", "date", "title"):
                if not row.get(field):
                    add("editorial", "warning", f"Recent catalog entry missing {field}.")
    try:
        feed = ET.parse(PUBLIC / "feed.xml")
        feed_links = [e.text for e in feed.findall(".//channel/item/link")]
        metrics["rss_items"] = len(feed_links)
        if isinstance(catalog, list) and catalog and feed_links:
            expected = SITE + "/issue?id=" + str(catalog[0].get("id"))
            if feed_links[0] != expected:
                add("editorial", "warning", "Latest RSS issue differs from catalog's first issue.")
    except (OSError, ET.ParseError) as exc:
        add("editorial", "error", f"RSS unreadable: {exc}")
    add("editorial", "info", "Semantic contradictions, source truth, and forecast claims still require human review.")

    # Growth: instrumentation readiness only. No analytics tokens or personal data.
    try:
        home = (PUBLIC / "index.html").read_text(encoding="utf-8")
        metrics["homepage_subscribe_link_present"] = "new-subscribers" in home
        if not metrics["homepage_subscribe_link_present"]:
            add("growth", "warning", "Homepage lacks expected subscriber anchor.")
        metrics["vercel_analytics_snippet_present"] = "/_vercel/insights/script.js" in home
        if not metrics["vercel_analytics_snippet_present"]:
            add("growth", "warning", "Homepage lacks Vercel Analytics snippet.")
    except OSError:
        add("growth", "error", "Cannot inspect homepage growth instrumentation.")
    add("growth", "info", "Visitor, Search Console and confirmed-subscriber metrics need authorized provider access; this audit does not fabricate conversion numbers.")

    errors = sum(f["level"] == "error" for f in findings)
    warnings = sum(f["level"] == "warning" for f in findings)
    return {"audit_version": 1, "generated_at": datetime.now(timezone.utc).isoformat(),
            "read_only": True, "summary": {"errors": errors, "warnings": warnings},
            "metrics": metrics, "findings": findings}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--scope", choices=("daily", "weekly", "all"), default="all")
    args = parser.parse_args()
    report = audit()
    if args.scope != "all":
        selected = {"daily": {"forecast", "data", "machine-readable"},
                    "weekly": {"seo", "editorial", "growth"}}[args.scope]
        report["findings"] = [f for f in report["findings"] if f["area"] in selected]
        report["summary"] = {
            "errors": sum(f["level"] == "error" for f in report["findings"]),
            "warnings": sum(f["level"] == "warning" for f in report["findings"]),
        }
    report["scope"] = args.scope
    encoded = json.dumps(report, indent=2, ensure_ascii=False) + "\n"
    print(encoded)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(encoded, encoding="utf-8")
    return 1 if report["summary"]["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
