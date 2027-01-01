"""Extract a legacy register of published editorial forecasts.

The register quotes repo content. It does not invent horizons, does not assign
outcomes, and does not write into the live prospective ledger.
"""

from __future__ import annotations

import json
import re
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from .common import ISSUE_PAGES_DIR, ISSUES_DIR, LEGACY_PATH, PUBLIC_LEGACY_PATH, write_json

WORD_PCT = {
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60,
    "twenty-five": 25, "thirty-five": 35, "forty-five": 45, "fifty-five": 55,
}


class _TableParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.tables: list[dict[str, Any]] = []
        self._table: dict[str, Any] | None = None
        self._row: list[str] | None = None
        self._cell: list[str] | None = None
        self._in_th = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "table":
            self._table = {"headers": [], "rows": []}
            self.tables.append(self._table)
        elif tag == "tr" and self._table is not None:
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = []
            self._in_th = tag == "th"

    def handle_endtag(self, tag: str) -> None:
        if tag in ("td", "th") and self._cell is not None and self._table is not None and self._row is not None:
            text = re.sub(r"\s+", " ", "".join(self._cell)).strip()
            if self._in_th:
                self._table["headers"].append(text)
            else:
                self._row.append(text)
            self._cell = None
        elif tag == "tr" and self._row is not None and self._table is not None:
            if self._row:
                self._table["rows"].append(self._row)
            self._row = None
        elif tag == "table":
            self._table = None

    def handle_data(self, data: str) -> None:
        if self._cell is not None:
            self._cell.append(data)


def _strip_tags(html: str) -> str:
    text = re.sub(r"<[^>]+>", " ", html)
    return re.sub(r"\s+", " ", text).strip()


def _issue_meta(slug: str) -> dict[str, Any]:
    path = ISSUES_DIR / f"{slug}.json"
    if not path.exists():
        return {"id": slug}
    return json.loads(path.read_text(encoding="utf-8"))


def _horizon_quotes(html: str) -> list[str]:
    text = _strip_tags(html)
    quotes = []
    patterns = [
        r"They are not a calendar\.[^.]*\.",
        r"Four paths through [^.]+\.",
        r"Four scenarios through [^.<]+",
        r"Three scenarios through [^.<]+",
        r"Weights through [^.<]+",
        r"through 16 September[^.]*\.",
        r"through ~30 Sep / FOMC week",
        r"Horizon soft;[^.]*\.",
        r"What to watch next \(24[–-]72 hours\)",
    ]
    for pat in patterns:
        for match in re.finditer(pat, text, flags=re.I):
            quote = match.group(0).strip()
            if quote not in quotes:
                quotes.append(quote)
    return quotes


def _no_fixed_horizon(quotes: list[str], html: str) -> bool:
    blob = " ".join(quotes) + " " + _strip_tags(html)
    if re.search(r"not a calendar|not by a date|Horizon soft", blob, flags=re.I):
        return True
    if re.search(r"through \d{1,2} (January|February|March|April|May|June|July|August|September|October|November|December)", blob, flags=re.I):
        return False
    if re.search(r"through \d{1,2} (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)", blob, flags=re.I):
        return False
    if re.search(r"through 16 September|through 30 September|through 27 September|through 16 October|through 15 December|through 18 December", blob, flags=re.I):
        return False
    return True


def _status_for(no_horizon: bool) -> list[str]:
    flags = ["legacy_not_prospectively_recorded", "unscorable"]
    if no_horizon:
        flags.append("unscorable_no_fixed_horizon")
    else:
        flags.append("published_horizon_language_recorded_not_scored")
    flags.append("no_outcome_assigned")
    return flags


def _weight_tables(tables: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for table in tables:
        headers = [h.lower() for h in table["headers"]]
        if "weight" in headers:
            out.append(table)
    return out


def _probability_tables(tables: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for table in tables:
        headers = " ".join(table["headers"]).lower()
        if "weight" in headers:
            continue
        if "probab" in headers or "touch" in headers:
            out.append(table)
        elif any(re.search(r"~?\d+%", cell) for row in table["rows"] for cell in row):
            # Keep only tables whose first data column looks like named events and
            # another column is a desk probability. Skip meter tables.
            if table["headers"] and table["headers"][0].lower() in {
                "event", "level", "item", "question", "pengu touch",
                "pengu touch (conditional on btc ~$46k)",
            }:
                out.append(table)
    return out


def _parse_pct(text: str) -> float | None:
    match = re.search(r"(\d+(?:\.\d+)?)\s*%", text)
    return float(match.group(1)) if match else None


def extract_issue(slug: str, html: str) -> dict[str, Any]:
    parser = _TableParser()
    parser.feed(html)
    meta = _issue_meta(slug)
    quotes = _horizon_quotes(html)
    no_horizon = _no_fixed_horizon(quotes, html)
    source = {
        "issue_id": meta.get("id") or slug,
        "issue_slug": slug,
        "issue_date": meta.get("date"),
        "kicker": meta.get("kicker"),
        "title": meta.get("title"),
        "source_page": f"public/issue-pages/{slug}.html",
        "source_body": f"public/issues/{slug}.body.html",
        "horizon_quotes": quotes,
    }
    forecasts: list[dict[str, Any]] = []

    for table in _weight_tables(parser.tables):
        headers = table["headers"]
        rows = []
        for raw in table["rows"]:
            cells = {headers[i]: raw[i] if i < len(raw) else "" for i in range(len(headers))}
            weight_text = cells.get("Weight") or cells.get("weight") or ""
            rows.append({
                "published_cells": cells,
                "published_probability_pct": _parse_pct(weight_text),
                "published_weight_text": weight_text,
            })
        forecasts.append({
            "kind": "scenario_weight_table",
            "headers": headers,
            "outcomes": rows,
            "status": _status_for(no_horizon),
        })

    text = _strip_tags(html)
    for match in re.finditer(
        r"(Bull|Base|Bear|Crash|Correction|Range|Repair|Structural|Severe tail)[^.]{0,40}?\((\d+(?:\.\d+)?)%\)",
        text,
    ):
        forecasts.append({
            "kind": "prose_named_weight",
            "quote": match.group(0),
            "label": match.group(1),
            "published_probability_pct": float(match.group(2)),
            "status": _status_for(no_horizon),
        })

    def as_pct(token: str) -> float | None:
        token = token.lower()
        if token in WORD_PCT:
            return float(WORD_PCT[token])
        try:
            return float(token)
        except ValueError:
            return None

    triple_re = re.compile(
        r"(twenty(?:-five)?|thirty(?:-five)?|forty(?:-five)?|fifty(?:-five)?|\d+)\s*/\s*"
        r"(twenty(?:-five)?|thirty(?:-five)?|forty(?:-five)?|fifty(?:-five)?|\d+)\s*/\s*"
        r"(twenty(?:-five)?|thirty(?:-five)?|forty(?:-five)?|fifty(?:-five)?|\d+)"
        r"\s*,?\s*bull\s*/\s*base\s*/\s*bear",
        flags=re.I,
    )
    for triple in triple_re.finditer(text):
        forecasts.append({
            "kind": "prose_bull_base_bear",
            "quote": triple.group(0),
            "published_probability_pct": {
                "bull": as_pct(triple.group(1)),
                "base": as_pct(triple.group(2)),
                "bear": as_pct(triple.group(3)),
            },
            "status": _status_for(no_horizon),
        })

    for match in re.finditer(r"\b(Bull|Base|Bear)\s+(\d+(?:\.\d+)?)\s*:", text):
        forecasts.append({
            "kind": "prose_named_weight",
            "quote": match.group(0),
            "label": match.group(1),
            "published_probability_pct": float(match.group(2)),
            "status": _status_for(no_horizon),
        })

    for match in re.finditer(r"<h3>([^<]+?—\s*\d+(?:\.\d+)?%)</h3>", html):
        heading = match.group(1).strip()
        forecasts.append({
            "kind": "heading_scenario_weight",
            "quote": heading,
            "published_probability_pct": _parse_pct(heading),
            "status": _status_for(no_horizon),
        })

    for table in _probability_tables(parser.tables):
        rows = []
        headers = table["headers"]
        for raw in table["rows"]:
            cells = {headers[i] if i < len(headers) else f"col{i}": raw[i] if i < len(raw) else ""
                     for i in range(max(len(headers), len(raw)))}
            rows.append({"published_cells": cells})
        forecasts.append({
            "kind": "published_probability_table",
            "headers": headers,
            "rows": rows,
            "status": _status_for(no_horizon),
        })

    # Deduplicate identical prose quotes.
    seen = set()
    unique = []
    for item in forecasts:
        key = json.dumps(item, sort_keys=True)
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)

    return {
        **source,
        "extracted_forecasts": unique,
        "extraction": "faithful_quote_from_repo_html" if unique else "no_quantitative_forecast_extracted",
        "status": _status_for(no_horizon) if unique else ["no_quantitative_forecast_extracted"],
        "outcomes_assigned": False,
        "scores_assigned": False,
    }


def build_register(pages_dir: Path | None = None) -> dict[str, Any]:
    directory = pages_dir or ISSUE_PAGES_DIR
    issues = []
    for path in sorted(directory.glob("*.html")):
        slug = path.stem
        issues.append(extract_issue(slug, path.read_text(encoding="utf-8")))
    extracted = sum(1 for i in issues if i["extracted_forecasts"])
    return {
        "license": "CC-BY-4.0",
        "register": "editorial-forecast-legacy",
        "purpose": (
            "Published editorial forecasts quoted from repository issue HTML. "
            "These records were not entered in the prospective ledger at publication. "
            "No horizon was invented. No outcome or score is assigned."
        ),
        "live_ledger": "research/editorial-forecast-ledger/ledger.jsonl",
        "issue_count": len(issues),
        "issues_with_extracted_forecasts": extracted,
        "issues": issues,
    }


def write_register(register: dict[str, Any] | None = None) -> dict[str, Any]:
    data = register or build_register()
    write_json(LEGACY_PATH, data)
    write_json(PUBLIC_LEGACY_PATH, data)
    return data
