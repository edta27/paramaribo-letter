#!/usr/bin/env python3
"""Build sitemap.xml, feed.xml and llms.txt from public/catalog.json.

Reads catalog.json. Never writes it. JSON data exports stay out of the sitemap;
they are linked from the Forecast Intelligence HTML page and from llms.txt.
"""

from __future__ import annotations

import html
import json
import subprocess
import xml.etree.ElementTree as ET
from datetime import date as Date
from email.utils import format_datetime
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / "public"
SITE = "https://www.paramariboletter.com"
CATALOG = PUBLIC / "catalog.json"

# Indexable HTML pages that are not generated from the issue or case catalogs.
STATIC_PAGES = (
    ("/agents", "public/agents.html", "0.8"),
    ("/charts", "public/charts.html", "0.75"),
    ("/forecast-intelligence", "public/forecast-intelligence.html", "0.8"),
    ("/btc-pengu-forecast-audit", "public/btc-pengu-forecast-audit.html", "0.8"),
    ("/controller-tail-risk-oos", "public/controller-tail-risk-oos.html", "0.8"),
    ("/emily-vulnerability-index-eval", "public/emily-vulnerability-index-eval.html", "0.8"),
    ("/research-standards", "public/research-standards.html", "0.8"),
    ("/research-data", "public/research-data.html", "0.75"),
    ("/market-data-downloader", "public/market-data-downloader.html", "0.7"),
    ("/cases", "public/cases.html", "0.8"),
    ("/emily", "public/emily.html", "0.85"),
    ("/desk", "public/desk/index.html", "0.6"),
)


def load_issues() -> list[dict]:
    rows = json.loads(CATALOG.read_text())
    if not isinstance(rows, list):
        raise SystemExit("catalog.json must be a list of issues")
    return rows


def iso_day(value: str | None) -> str | None:
    if not value:
        return None
    day = str(value).strip()[:10]
    try:
        Date.fromisoformat(day)
    except ValueError:
        return None
    return day


def git_history_is_shallow() -> bool:
    """True when git cannot see a path's real last commit.

    actions/checkout defaults to fetch-depth 1. In that shallow clone,
    `git log -1 -- path` reports HEAD's commit date for every file, which
    would stamp the build day onto pages that did not change.
    """
    try:
        out = subprocess.check_output(
            ["git", "-C", str(ROOT), "rev-parse", "--is-shallow-repository"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip().lower()
    except (OSError, subprocess.CalledProcessError):
        return False
    return out == "true"


def git_lastmod(rel: str) -> str | None:
    if git_history_is_shallow():
        return None
    try:
        out = subprocess.check_output(
            ["git", "-C", str(ROOT), "log", "-1", "--format=%cs", "--", rel],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        return None
    return iso_day(out)


def json_day(path: Path, *keys: str) -> str | None:
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return None
    if isinstance(data, list) and data:
        data = data[-1]
    if not isinstance(data, dict):
        return None
    for key in keys:
        day = iso_day(data.get(key) if isinstance(data.get(key), str) else None)
        if day:
            return day
    return None


def newest_day(*values: str | None) -> str | None:
    days = [d for d in values if d]
    return max(days) if days else None


def page_lastmod(rel: str, *json_days: str | None) -> str | None:
    return newest_day(git_lastmod(rel), *json_days)


def existing_sitemap_lastmods() -> dict[str, str]:
    path = PUBLIC / "sitemap.xml"
    if not path.exists():
        return {}
    try:
        tree = ET.parse(path)
    except ET.ParseError:
        return {}
    ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    found: dict[str, str] = {}
    for url in tree.findall("s:url", ns):
        loc = url.find("s:loc", ns)
        lastmod = url.find("s:lastmod", ns)
        if loc is not None and loc.text and lastmod is not None and lastmod.text:
            day = iso_day(lastmod.text)
            if day:
                found[loc.text] = day
    return found


def write_sitemap(issues: list[dict]) -> None:
    urlset = ET.Element("urlset", xmlns="http://www.sitemaps.org/schemas/sitemap/0.9")
    previous = existing_sitemap_lastmods()

    def add(loc: str, lastmod: str | None = None, priority: str = "0.5") -> None:
        chosen = newest_day(lastmod, previous.get(loc))
        url = ET.SubElement(urlset, "url")
        ET.SubElement(url, "loc").text = loc
        if chosen:
            ET.SubElement(url, "lastmod").text = chosen
        ET.SubElement(url, "priority").text = priority

    add(f"{SITE}/", issues[0]["date"] if issues else None, "1.0")
    fi_day = json_day(PUBLIC / "forecast-intelligence.json", "generated_at")
    emily_day = json_day(PUBLIC / "emily-history.json", "updated_at")
    for path, rel, priority in STATIC_PAGES:
        extra = None
        if path == "/forecast-intelligence":
            extra = fi_day
        elif path == "/emily":
            extra = emily_day
        add(f"{SITE}{path}", page_lastmod(rel, extra), priority)
    import build_topics

    for loc, lastmod in build_topics.sitemap_entries():
        add(loc, lastmod, "0.85")
    cases_path = PUBLIC / "cases" / "catalog.json"
    cases = []
    if cases_path.exists():
        raw = json.loads(cases_path.read_text())
        if isinstance(raw, list):
            cases = raw
    for case in cases:
        add(f"{SITE}/case?id={case['id']}", case.get("date"), "0.75")
    for issue in issues:
        add(f"{SITE}/issue?id={issue['id']}", issue.get("date"), "0.7")

    tree = ET.ElementTree(urlset)
    ET.indent(tree, space="  ")
    out = PUBLIC / "sitemap.xml"
    tree.write(out, encoding="utf-8", xml_declaration=True)
    print(f"wrote {out.relative_to(ROOT)} ({len(list(urlset))} urls)")


def rfc822(iso: str) -> str:
    """RSS 2.0 wants RFC 822 dates; readers and validators reject bare YYYY-MM-DD."""
    try:
        day = Date.fromisoformat(iso)
    except ValueError:
        return ""
    return format_datetime(datetime(day.year, day.month, day.day, 12, tzinfo=timezone.utc))


def write_rss(issues: list[dict]) -> None:
    items = []
    for issue in issues[:50]:
        link = f"{SITE}/issue?id={html.escape(issue['id'], quote=True)}"
        title = html.escape(issue.get("title") or issue["id"])
        dek = html.escape(issue.get("dek") or "")
        date = rfc822(issue.get("date") or "")
        items.append(
            f"""    <item>
      <title>{title}</title>
      <link>{link}</link>
      <guid isPermaLink="true">{link}</guid>
      <pubDate>{html.escape(date)}</pubDate>
      <description>{dek}</description>
    </item>"""
        )
    body = "\n".join(items)
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">
  <channel>
    <title>The Paramaribo Letter</title>
    <link>{SITE}/</link>
    <description>Desk notes from a multi-agent research council on Bitcoin, macro liquidity, equities, and event risk. Educational scenario research, not advice.</description>
    <language>en-us</language>
    <atom:link href="{SITE}/feed.xml" rel="self" type="application/rss+xml" />
    <docs>{SITE}/feed.xml</docs>
{body}
  </channel>
</rss>
"""
    out = PUBLIC / "feed.xml"
    out.write_text(xml)
    print(f"wrote {out.relative_to(ROOT)} ({min(len(issues), 50)} items)")


LLMS_PATH = PUBLIC / "llms.txt"
LLMS_FULL_PATH = PUBLIC / "llms-full.txt"
FI_HTML = PUBLIC / "forecast-intelligence.html"
FI_SUMMARY_START = "<!-- fi-static-summary:start -->"
FI_SUMMARY_END = "<!-- fi-static-summary:end -->"


def catalog_issue_url(issue: dict) -> str:
    return f"{SITE}/issue?id={issue['id']}"


def write_llms(issues: list[dict]) -> None:
    latest = issues[0] if issues else None
    latest_lines = []
    for issue in issues[:8]:
        title = issue.get("title") or issue["id"]
        dek = (issue.get("dek") or "").replace("\n", " ").strip()
        note = f"{issue.get('date') or ''} {issue.get('kicker') or ''}".strip()
        if dek:
            note = f"{note}. {dek}" if note else dek
        latest_lines.append(f"- [{title}]({catalog_issue_url(issue)}): {note}")
    latest_block = "\n".join(latest_lines) if latest_lines else "- No issues are listed in catalog.json."
    latest_human = (
        f"- [Latest issue]({catalog_issue_url(latest)}): {latest.get('title') or latest['id']}"
        if latest
        else "- Latest issue: catalog.json is empty."
    )
    text = f"""# The Paramaribo Letter

> Independent Bitcoin, crypto and macro research newsletter. Educational scenario research, not personalized advice. The live Forecast Intelligence track record is small: most issued forecasts are still open.

Base URL: {SITE}/

This file is generated from `public/catalog.json` and the static research pages. It does not write the catalog. Canonical host: {SITE}. Machine-readable research files are documented at {SITE}/research-data.

Key limits: Forecast Intelligence probabilities are model-implied and uncalibrated until a larger resolved sample exists. Editorial scenario weights from already published issues are quoted in a legacy register and are not scored. The 48-week BTC/PENGU audit is a retrospective reconstruction, not the live ledger.

License: source code is MIT. Newsletter issues, research data, ledgers, reports, and documentation are CC BY 4.0. Credit The Paramaribo Letter, link the original canonical URL, name CC BY 4.0, and say if you changed the material. Preferred citation for an issue: The Paramaribo Letter. "{{issue title}}." {{YYYY-MM-DD}}. {SITE}/issue?id={{issue-id}}. Preferred citation for a dataset: The Paramaribo Letter. {{dataset or file name}}. Retrieved {{YYYY-MM-DD}}. {{canonical URL}}. Details: {SITE}/research-data.

## Pages

- [Home]({SITE}/): Current issue and archive.
- [Latest issues]({SITE}/feed.xml): RSS of recent letters. HTML archive is the homepage.
{latest_human}
- [Methodology and agents]({SITE}/agents): How Emily, specialists, the Controller and the Challenger produce a forecast.
- [Research standards]({SITE}/research-standards): Evaluation rules, limitations and disclosures.
- [Forecast Intelligence]({SITE}/forecast-intelligence): Live evidence, regimes, Challenger findings and ledger summary.
- [BTC and PENGU forecast audit]({SITE}/btc-pengu-forecast-audit): 48-week retrospective weekly-low reconstruction.
- [Controller tail-risk evaluation]({SITE}/controller-tail-risk-oos): Out-of-sample weekly-low and Controller tail-risk scores. PENGU crash-week reconstruction missed 9/9 weeks.
- [Emily vulnerability index evaluation]({SITE}/emily-vulnerability-index-eval): Historical stress evaluation. The index has no published outcome or horizon. Held-out 7-day AUC 0.31.
- [Research data]({SITE}/research-data): Human-readable notes on the public JSON and feed endpoints, including CC BY 4.0 licensing and citation.
- [Emily]({SITE}/emily): Daily market snapshot, panic vulnerability and active panic.
- [Charts]({SITE}/charts): Chart desk packs and the long-horizon atlas.
- [Cases]({SITE}/cases): Desk case studies.
- [Equity desk]({SITE}/desk): Watchlist quotes and filings.

## Latest issues

{latest_block}

## Machine-readable data

- [Research data documentation]({SITE}/research-data): URL, cadence, fields, verification, limitations, license, and citation for each public export.
- [Issue catalog]({SITE}/catalog.json): Published issue metadata. Source of this file list.
- [Forecast Intelligence snapshot]({SITE}/forecast-intelligence.json): Latest FI build, including evidence, forecasts, Challenger and ledger summary.
- [Forecast Intelligence ledger]({SITE}/forecast-ledger.json): Public export of the hash-chained FI ledger.
- [Editorial forecast ledger]({SITE}/editorial-forecast-ledger.json): Prospective editorial ledger. Separate from Forecast Intelligence.
- [Editorial legacy register]({SITE}/editorial-forecast-legacy-register.json): Quoted historical editorial forecasts. Unscorable.
- [Emily history]({SITE}/emily-history.json): Daily Emily snapshot rows.
- [Controller tail-risk results]({SITE}/controller-tail-risk-oos-results.json): Machine-readable out-of-sample tail-risk evaluation.
- [Emily vulnerability evaluation results]({SITE}/emily-vulnerability-index-eval-results.json): Machine-readable vulnerability-index evaluation.
- [Chart catalog]({SITE}/charts/catalog.json): Chart desk pack index.
- [Chart atlas]({SITE}/charts/atlas.json): Long-horizon chart briefs.
- [Case catalog]({SITE}/cases/catalog.json): Case study index.
- [RSS feed]({SITE}/feed.xml): Recent issues.
- [Sitemap]({SITE}/sitemap.xml): Indexable HTML pages.
- [Full llms.txt]({SITE}/llms-full.txt): Same map with the complete catalog issue list.

## Optional

- [Market data downloader]({SITE}/market-data-downloader): Notebook and notes for public market series.
- [robots.txt]({SITE}/robots.txt): Crawl rules and sitemap location.
"""
    LLMS_PATH.write_text(text)
    print(f"wrote {LLMS_PATH.relative_to(ROOT)}")

    full_issues = []
    for issue in issues:
        title = issue.get("title") or issue["id"]
        dek = (issue.get("dek") or "").replace("\n", " ").strip()
        full_issues.append(
            f"- [{title}]({catalog_issue_url(issue)}): {issue.get('date') or ''} {issue.get('kicker') or ''}. {dek}".rstrip()
        )
    packs = sorted((PUBLIC / "charts" / "packs").glob("*.json"))
    pack_lines = "\n".join(
        f"- [{path.stem}]({SITE}/charts/packs/{path.name}): Chart desk pack JSON."
        for path in packs
    )
    full = text.replace(
        f"- [Full llms.txt]({SITE}/llms-full.txt): Same map with the complete catalog issue list.\n",
        f"- [Concise llms.txt]({SITE}/llms.txt): Shorter map of the same site.\n",
    )
    full = full.replace("# The Paramaribo Letter\n", "# The Paramaribo Letter\n\nFull issue and chart-pack list.\n", 1)
    full += "\n## All catalog issues\n\n" + ("\n".join(full_issues) if full_issues else "- None.") + "\n"
    full += "\n## Chart packs\n\n" + (pack_lines or "- None.") + "\n"
    LLMS_FULL_PATH.write_text(full)
    print(f"wrote {LLMS_FULL_PATH.relative_to(ROOT)}")


def _latest_resolutions(records: list[dict]) -> dict[str, dict]:
    latest: dict[str, dict] = {}
    for rec in records:
        if rec.get("type") != "resolution":
            continue
        payload = rec.get("payload") or {}
        fid = payload.get("forecast_id")
        if fid:
            latest[fid] = payload
    return latest


def _is_completed_resolution(payload: dict | None) -> bool:
    """A data_gap row is an attempted resolution, not a completed forecast."""
    return bool(payload) and payload.get("status") != "data_gap"


def _ledger_counts(path: Path) -> dict[str, int]:
    data = json.loads(path.read_text(encoding="utf-8"))
    records = data.get("records") or []
    issued_ids = {
        r.get("payload", {}).get("forecast_id")
        for r in records
        if r.get("type") in ("issue", "revision") and r.get("payload", {}).get("forecast_id")
    }
    latest = _latest_resolutions(records)
    resolved_ids = {fid for fid in issued_ids if _is_completed_resolution(latest.get(fid))}
    return {
        "entries": len(records),
        "issued": len(issued_ids),
        "resolved": len(resolved_ids),
        "open": len(issued_ids - resolved_ids),
    }


def _emily_live_snapshot() -> dict:
    path = PUBLIC / "emily-live.js"
    if not path.exists():
        return {}
    text = path.read_text(encoding="utf-8")
    if "window.EMILY_LIVE=" not in text:
        return {}
    payload = text.split("window.EMILY_LIVE=", 1)[1].strip()
    if payload.endswith(";"):
        payload = payload[:-1]
    try:
        data = json.loads(payload)
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def _emily_stale_notice_html(snapshot: dict) -> str:
    items: list[str] = []
    labels = {
        "vix": "VIX", "ten_year": "US 10-year yield", "hy": "High-yield spread", "oil": "WTI oil",
        "dollar": "Broad dollar", "sp500": "S&P 500", "nasdaq": "Nasdaq",
    }
    macro = snapshot.get("macro") or {}
    if isinstance(macro, dict):
        for key, row in macro.items():
            if isinstance(row, dict) and row.get("stale"):
                date = row.get("observation_date") or row.get("date") or "unknown"
                items.append(f"{html.escape(labels.get(str(key), str(key)))} last observed {html.escape(str(date))}")
    consumer = snapshot.get("consumer")
    if isinstance(consumer, dict) and consumer.get("stale"):
        date = consumer.get("observation_date") or consumer.get("date") or "unknown"
        items.append(f"Consumer exhaustion last observed {html.escape(str(date))}")
    equity = snapshot.get("equity_rates")
    if isinstance(equity, dict) and equity.get("stale"):
        date = equity.get("observation_date") or equity.get("latest_date") or equity.get("date") or "unknown"
        items.append(f"Equity–rates divergence last observed {html.escape(str(date))}")
    if not items:
        return ""
    badges = []
    for key, row in (macro.items() if isinstance(macro, dict) else []):
        if isinstance(row, dict) and row.get("stale"):
            date = html.escape(str(row.get("observation_date") or row.get("date") or "unknown"))
            badges.append(
                f"{html.escape(labels.get(str(key), str(key)))} {html.escape(str(row.get('value', '—')))} "
                f'<span class="emily-stale-badge">stale — last observed {date} (FRED outage)</span>'
            )
    extra = (" Carried Emily inputs: " + " · ".join(badges) + ".") if badges else ""
    return (
        '<div class="note emily-stale-notice" role="status">'
        "<strong>Some macro inputs are stale.</strong> "
        "FRED did not refresh, so Emily is carrying the last verified print. "
        + " · ".join(items)
        + "."
        + extra
        + "</div>"
    )


def write_emily_stale_fallback() -> None:
    """Refresh Emily's no-JS macro table from the published snapshot. Does not write catalog.json."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("update_emily", ROOT / "scripts" / "update_emily.py")
    if spec is None or spec.loader is None:
        raise SystemExit("could not load scripts/update_emily.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    snapshot = _emily_live_snapshot()
    if snapshot:
        module.write_stale_fallback(snapshot)
        print(f"wrote Emily no-JS fallback in {(PUBLIC / 'emily.html').relative_to(ROOT)}")


def write_fi_static_summary() -> None:
    html_text = FI_HTML.read_text(encoding="utf-8")
    fi = json.loads((PUBLIC / "forecast-intelligence.json").read_text(encoding="utf-8"))
    fi_counts = _ledger_counts(PUBLIC / "forecast-ledger.json")
    ed = json.loads((PUBLIC / "editorial-forecast-ledger.json").read_text(encoding="utf-8"))
    executive = fi.get("executive") or {}
    headline = executive.get("headline") or "Forecast Intelligence snapshot"
    generated = fi.get("generated_at") or "unknown"
    blocked = bool((fi.get("challenger") or {}).get("blocked_issuance"))
    block_note = (
        " New Forecast Intelligence issuance is currently withheld because the reference price did not verify."
        if blocked
        else ""
    )
    summary = f"""{FI_SUMMARY_START}
        <section class="emily-hero">
          <div class="thesis-eyebrow">Emily · Forecast Intelligence</div>
          <h1>Forecast Intelligence</h1>
          <p class="lede">{html.escape(headline)}</p>
          <p class="note">Last updated {html.escape(str(generated))}. Ledger records: {fi_counts["entries"]}. Issued forecasts: {fi_counts["issued"]}. Resolved: {fi_counts["resolved"]}. Still open: {fi_counts["open"]}. Editorial ledger issued forecasts: {int(ed.get("issued_forecasts") or 0)}.{html.escape(block_note)} Probabilities are model-implied and uncalibrated. This summary is in the first HTML response; charts and tables still load from the JSON file.</p>
          {_emily_stale_notice_html(_emily_live_snapshot())}
        </section>
        <noscript><p class="note">JavaScript renders the full evidence tables. The same snapshot is at <a href="/forecast-intelligence.json">/forecast-intelligence.json</a>.</p></noscript>
        <p class="note">Machine-readable data: <a href="/forecast-intelligence.json">forecast-intelligence.json</a> · <a href="/forecast-ledger.json">forecast-ledger.json</a> · <a href="/editorial-forecast-ledger.json">editorial-forecast-ledger.json</a> · <a href="/research-data">research data documentation</a> · <a href="/btc-pengu-forecast-audit">48-week forecast audit</a> · <a href="/controller-tail-risk-oos">Controller tail-risk evaluation</a> · <a href="/emily-vulnerability-index-eval">Emily vulnerability evaluation</a>.</p>
        {FI_SUMMARY_END}"""
    if FI_SUMMARY_START in html_text and FI_SUMMARY_END in html_text:
        before, rest = html_text.split(FI_SUMMARY_START, 1)
        _, after = rest.split(FI_SUMMARY_END, 1)
        html_text = before + summary + after
    else:
        start = html_text.find('<div id="fi-root"')
        if start < 0:
            raise SystemExit("forecast-intelligence.html is missing #fi-root")
        open_end = html_text.find(">", start)
        close = html_text.find("</div>", open_end)
        html_text = html_text[: open_end + 1] + "\n" + summary + "\n      " + html_text[close:]
    FI_HTML.write_text(html_text, encoding="utf-8")
    print(f"wrote static summary in {FI_HTML.relative_to(ROOT)}")


def main() -> int:
    issues = load_issues()
    write_sitemap(issues)
    write_rss(issues)
    write_llms(issues)
    write_fi_static_summary()
    write_emily_stale_fallback()
    return 0



if __name__ == "__main__":
    raise SystemExit(main())
