"""CLI helpers for validating ledger files and issue drafts."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .legacy import extract_issue
from .schema import validate_forecast


def load_draft(path: Path) -> Any:
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".json":
        return json.loads(text)
    return text


def validate_draft_payload(data: Any) -> list[str]:
    if isinstance(data, dict) and "forecasts" in data:
        problems = []
        for i, item in enumerate(data["forecasts"]):
            problems.extend(validate_forecast(item, prefix=f"forecasts[{i}]."))
        return problems
    if isinstance(data, dict) and "outcomes" in data:
        return validate_forecast(data)
    if isinstance(data, list):
        problems = []
        for i, item in enumerate(data):
            problems.extend(validate_forecast(item, prefix=f"[{i}]."))
        return problems
    if isinstance(data, str):
        return validate_issue_html(data)
    return ["draft must be a forecast object, a list of forecasts, or issue HTML"]


def validate_issue_html(html: str) -> list[str]:
    """Flag-only checks for a newsletter draft. Does not invent missing conditions."""
    problems: list[str] = []
    extracted = extract_issue("draft", html)
    forecasts = extracted.get("extracted_forecasts") or []
    weight_tables = [f for f in forecasts if f.get("kind") == "scenario_weight_table"]
    if not weight_tables and not forecasts:
        problems.append("no quantitative editorial forecast found in the draft")
        return problems
    text = re.sub(r"<[^>]+>", " ", html)
    if re.search(r"not a calendar|not by a date|24[–-]72 hours", text, flags=re.I):
        problems.append("quantitative forecast lacks a fixed evaluation horizon")
    if not re.search(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", html):
        problems.append("draft does not record UTC ISO 8601 issuance or horizon timestamps")
    for table in weight_tables:
        pcts = [row.get("published_probability_pct") for row in table.get("outcomes") or []]
        if any(p is None for p in pcts):
            problems.append("scenario table has a weight that is not a published percent")
        elif abs(sum(pcts) - 100.0) > 0.51:
            problems.append(f"scenario weights sum to {sum(pcts)}%, not 100%")
        for row in table.get("outcomes") or []:
            cells = row.get("published_cells") or {}
            confirm = " ".join(str(v) for k, v in cells.items() if k.lower() in {"confirm", "confirms", "claim"})
            if confirm and not re.search(r"close|high|low|touch", confirm, flags=re.I):
                problems.append("a scenario confirm/claim is not a measurable price event")
            if re.search(r"ETF|OI|credit|VIX|forced selling|transmission", confirm, flags=re.I):
                problems.append("a scenario confirm mixes non-price conditions; flag without rewriting the draft")
    if not re.search(r"Coinbase|Bitstamp|completed UTC", html, flags=re.I):
        problems.append("draft does not name a resolution data source")
    return problems
