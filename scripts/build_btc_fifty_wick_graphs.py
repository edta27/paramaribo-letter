#!/usr/bin/env python3
"""Build the publication charts for Paramaribo Letter Issue 40.

Reads the frozen Coinbase, Yahoo, and FRED tables in research/. Does not fetch.
"""

from __future__ import annotations

import csv
import html
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DAILY = ROOT / "research" / "btc-fifty-wick-2026-12-25.csv"
CROSS = ROOT / "research" / "cross-asset-dec17-to-dec24-2026.csv"
OAS = ROOT / "research" / "hy-oas-dec16-to-dec23-2026.csv"
OUT = ROOT / "public" / "images"
PACK = ROOT / "public" / "charts" / "packs" / "2026-12-25-the-fifty-thousand-wick-printed.json"
CATALOG = ROOT / "public" / "charts" / "catalog.json"
RETRIEVED = "25 Dec 2026 · 8:05 a.m. CT / 14:05 UTC"

BG = "#0e1721"
PANEL = "#122131"
GRID = "#2a3b4d"
TEXT = "#e6edf3"
MUTE = "#9eb0c1"
ACCENT = "#f1b56f"
CYAN = "#7ac7d4"
GREEN = "#79d3a3"
RED = "#ef8d8d"
YELLOW = "#e8d36c"


def read_csv(path: Path) -> list[dict[str, float | str | None]]:
    rows: list[dict[str, float | str | None]] = []
    with path.open(newline="") as fh:
        for raw in csv.DictReader(fh):
            row: dict[str, float | str | None] = {}
            for key, value in raw.items():
                if key in {"time", "date", "name"}:
                    row[key] = value
                    continue
                row[key] = None if value == "" else float(value)
            rows.append(row)
    return rows


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def start(width: int, height: int, title: str, desc: str, subtitle: str) -> list[str]:
    return [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" role="img" aria-labelledby="title desc">',
        f"<title id=\"title\">{esc(title)}</title>",
        f"<desc id=\"desc\">{esc(desc)}</desc>",
        f'<rect width="{width}" height="{height}" fill="{BG}"/>',
        "<style>text{font-family:Inter,ui-sans-serif,system-ui,-apple-system,BlinkMacSystemFont,\"Segoe UI\",sans-serif}.title{font-size:28px;font-weight:700;fill:%s}.sub{font-size:15px;fill:%s}.axis{font-size:13px;fill:%s}.note{font-size:12px;fill:%s}.label{font-size:13px;font-weight:600;fill:%s}</style>"
        % (TEXT, MUTE, MUTE, MUTE, TEXT),
        f'<text x="56" y="48" class="title">{esc(title)}</text>',
        f'<text x="56" y="76" class="sub">{esc(subtitle)}</text>',
    ]


def panel(lines: list[str], x: float, y: float, width: float, height: float) -> None:
    lines.append(
        f'<rect x="{x:.1f}" y="{y:.1f}" width="{width:.1f}" height="{height:.1f}" rx="8" fill="{PANEL}" stroke="{GRID}"/>'
    )


def y_pos(value: float, y_min: float, y_max: float, top: float, height: float) -> float:
    return top + (y_max - value) / (y_max - y_min) * height


def x_pos(index: int, count: int, left: float, width: float) -> float:
    return left + (index / (count - 1)) * width if count > 1 else left


def grid(lines, left, top, width, height, ticks, y_min, y_max, fmt) -> None:
    for tick in ticks:
        yy = y_pos(tick, y_min, y_max, top, height)
        lines.append(
            f'<line x1="{left:.1f}" y1="{yy:.1f}" x2="{left + width:.1f}" y2="{yy:.1f}" stroke="{GRID}"/>'
        )
        lines.append(
            f'<text x="{left - 12:.1f}" y="{yy + 4:.1f}" class="axis" text-anchor="end">{esc(fmt(tick))}</text>'
        )


def chart_path(rows: list[dict]) -> str:
    width, height = 1200, 740
    left, top, plot_w, plot_h = 94, 108, 980, 510
    y_min, y_max = 38_000, 62_000
    lines = start(
        width,
        height,
        "The $50,000 wick printed. The close did not.",
        "Daily Coinbase BTC-USD candles from 17 December through 24 December 2026. Every close is under $50,000. No completed high trades $50,000. 25 December is not plotted.",
        "Coinbase daily UTC candles · 17–24 Dec 2026 · 25 Dec is partial and is not plotted",
    )
    panel(lines, left, top, plot_w, plot_h)
    grid(
        lines,
        left,
        top,
        plot_w,
        plot_h,
        [40_000, 45_000, 50_000, 58_000],
        y_min,
        y_max,
        lambda v: f"${v / 1000:.0f}k",
    )
    for level, label, color in [
        (57_718, "1 Jul low", RED),
        (50_000, "$50,000", CYAN),
        (40_811, "5 Dec low", YELLOW),
    ]:
        yy = y_pos(level, y_min, y_max, top, plot_h)
        lines.append(
            f'<line x1="{left:.1f}" y1="{yy:.1f}" x2="{left + plot_w:.1f}" y2="{yy:.1f}" stroke="{color}" stroke-width="1.4" stroke-dasharray="7 5"/>'
        )
        lines.append(
            f'<text x="{left + plot_w + 8:.1f}" y="{yy + 4:.1f}" class="label" fill="{color}">{label}</text>'
        )
    candle_w = 36
    for i, row in enumerate(rows):
        xx = x_pos(i, len(rows), left + 50, plot_w - 160)
        op, hi, lo, cl = (
            float(row["btc_open"]),
            float(row["btc_high"]),
            float(row["btc_low"]),
            float(row["btc_close"]),
        )
        color = GREEN if cl >= op else RED
        yl, yh = y_pos(lo, y_min, y_max, top, plot_h), y_pos(hi, y_min, y_max, top, plot_h)
        yo, yc = y_pos(op, y_min, y_max, top, plot_h), y_pos(cl, y_min, y_max, top, plot_h)
        lines.append(
            f'<line x1="{xx:.1f}" y1="{yh:.1f}" x2="{xx:.1f}" y2="{yl:.1f}" stroke="{color}" stroke-width="1.6"/>'
        )
        lines.append(
            f'<rect x="{xx - candle_w / 2:.1f}" y="{min(yo, yc):.1f}" width="{candle_w}" height="{max(abs(yc - yo), 2.5):.1f}" fill="{color}" opacity="0.92" stroke="{color}"/>'
        )
        day = str(row["date"])[5:]
        lines.append(
            f'<text x="{xx:.1f}" y="{top + plot_h + 28:.1f}" class="axis" text-anchor="middle">{esc(day)}</text>'
        )
        if day in {"12-21", "12-24"}:
            lines.append(
                f'<text x="{xx:.1f}" y="{yc - 12:.1f}" class="label" text-anchor="middle">{cl / 1000:.1f}k</text>'
            )
    lines.append(
        f'<text x="{left + 10:.1f}" y="{height - 47}" class="note">21 Dec close $44,996. 24 Dec close $49,181. The 24 Dec high is $49,926. The 5 Dec low is drawn and is not a door. 25 Dec is not plotted.</text>'
    )
    lines.append(
        f'<text x="{left + plot_w:.1f}" y="{height - 22}" class="note" text-anchor="end">Source: Coinbase Exchange · retrieved {esc(RETRIEVED)}</text>'
    )
    lines.append("</svg>")
    return "\n".join(lines)


def chart_cross(rows: list[dict]) -> str:
    width, height = 1200, 740
    left, top, plot_w, plot_h = 110, 108, 980, 510
    y_min, y_max = -2, 12
    lines = start(
        width,
        height,
        "From 17 December to 24 December, Bitcoin and equities both rose.",
        "Percent change from the 17 December close to the 24 December close. Bitcoin, the S&P 500, the Nasdaq, and HYG all rose.",
        "Close to close · 17 Dec to 24 Dec 2026 · 25 Dec is a US cash holiday",
    )
    panel(lines, left, top, plot_w, plot_h)
    grid(lines, left, top, plot_w, plot_h, [0, 3, 6, 9], y_min, y_max, lambda v: f"{v:.0f}%")
    zero = y_pos(0, y_min, y_max, top, plot_h)
    lines.append(
        f'<line x1="{left:.1f}" y1="{zero:.1f}" x2="{left + plot_w:.1f}" y2="{zero:.1f}" stroke="{TEXT}" stroke-width="1.2"/>'
    )
    bar_w = 80
    gap = plot_w / (len(rows) + 1)
    for i, row in enumerate(rows):
        value = float(row["change_pct"])
        xx = left + gap * (i + 1) - bar_w / 2
        y1 = y_pos(value, y_min, y_max, top, plot_h)
        color = GREEN if value >= 0 else RED
        lines.append(
            f'<rect x="{xx:.1f}" y="{min(zero, y1):.1f}" width="{bar_w}" height="{max(abs(y1 - zero), 1.5):.1f}" fill="{color}" opacity="0.9"/>'
        )
        lines.append(
            f'<text x="{xx + bar_w / 2:.1f}" y="{top + plot_h + 28:.1f}" class="axis" text-anchor="middle">{esc(row["name"])}</text>'
        )
        label_y = y1 - 10 if value >= 0 else y1 + 18
        lines.append(
            f'<text x="{xx + bar_w / 2:.1f}" y="{label_y:.1f}" class="label" text-anchor="middle">{value:+.2f}%</text>'
        )
    lines.append(
        f'<text x="{left + 10:.1f}" y="{height - 47}" class="note">Bitcoin +9.85%. S&amp;P 500 +3.26%. Nasdaq +3.14%. HYG +0.14%. VIX is a level and is not plotted as a return.</text>'
    )
    lines.append(
        f'<text x="{left + plot_w:.1f}" y="{height - 22}" class="note" text-anchor="end">Source: Coinbase and Yahoo Finance · retrieved {esc(RETRIEVED)}</text>'
    )
    lines.append("</svg>")
    return "\n".join(lines)


def chart_oas(rows: list[dict]) -> str:
    width, height = 1200, 740
    left, top, plot_w, plot_h = 94, 108, 980, 510
    y_min, y_max = 3.45, 4.00
    lines = start(
        width,
        height,
        "High-yield OAS tightened back through 3.76%.",
        "ICE BofA US high-yield option-adjusted spread. 16 December prints 3.89%. 17 December prints 3.71%. 23 December prints 3.55%.",
        "FRED BAMLH0A0HYM2 · 16–23 Dec 2026 · 19 and 20 Dec are absent · 24 Dec is not in the file",
    )
    panel(lines, left, top, plot_w, plot_h)
    grid(
        lines,
        left,
        top,
        plot_w,
        plot_h,
        [3.55, 3.76, 3.90],
        y_min,
        y_max,
        lambda v: f"{v:.2f}%",
    )
    yy = y_pos(3.76, y_min, y_max, top, plot_h)
    lines.append(
        f'<line x1="{left:.1f}" y1="{yy:.1f}" x2="{left + plot_w:.1f}" y2="{yy:.1f}" stroke="{ACCENT}" stroke-width="1.4" stroke-dasharray="7 5"/>'
    )
    lines.append(
        f'<text x="{left + plot_w + 8:.1f}" y="{yy + 4:.1f}" class="label" fill="{ACCENT}">3.76%</text>'
    )
    pts = []
    for i, row in enumerate(rows):
        xx = x_pos(i, len(rows), left + 40, plot_w - 80)
        value = float(row["hy_oas"])
        yy = y_pos(value, y_min, y_max, top, plot_h)
        pts.append((xx, yy))
        day = str(row["date"])[5:]
        lines.append(f'<circle cx="{xx:.1f}" cy="{yy:.1f}" r="5.5" fill="{GREEN}"/>')
        lines.append(
            f'<text x="{xx:.1f}" y="{yy - 14:.1f}" class="label" text-anchor="middle">{value:.2f}</text>'
        )
        lines.append(
            f'<text x="{xx:.1f}" y="{top + plot_h + 28:.1f}" class="axis" text-anchor="middle">{esc(day)}</text>'
        )
    if len(pts) > 1:
        d = " ".join(("M" if i == 0 else "L") + f"{x:.1f},{y:.1f}" for i, (x, y) in enumerate(pts))
        lines.insert(-len(rows) * 3, f'<path d="{d}" fill="none" stroke="{GREEN}" stroke-width="2.2"/>')
    lines.append(
        f'<text x="{left + 10:.1f}" y="{height - 47}" class="note">16 Dec 3.89%. 17 Dec 3.71%. 23 Dec 3.55%. 19 and 20 Dec are a weekend, not zeroes. 24 Dec is missing.</text>'
    )
    lines.append(
        f'<text x="{left + plot_w:.1f}" y="{height - 22}" class="note" text-anchor="end">Source: FRED BAMLH0A0HYM2 · retrieved {esc(RETRIEVED)}</text>'
    )
    lines.append("</svg>")
    return "\n".join(lines)


def ms(iso: str) -> int:
    return int(datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp() * 1000)


# Chart Desk floors pack timestamps to whole seconds. Space categorical
# cross-asset bars one hour apart so Bitcoin, S&P 500, Nasdaq, and HYG
# stay on distinct x positions, and attach names for axis labels.
CROSS_STEP_MS = 60 * 60 * 1000


def write_pack(daily: list[dict], cross: list[dict], oas: list[dict]) -> None:
    pack = {
        "id": "2026-12-25-the-fifty-thousand-wick-printed",
        "date": "2026-12-25",
        "kicker": "Chart Desk · Issue 40",
        "title": "The $50,000 wick printed. The close did not.",
        "dek": "Seven closes after 17 December stayed under $50,000. 24 December closed at $49,181. 25 December traded $50,681 and has not closed. High-yield OAS printed 3.55% on 23 December.",
        "asOf": "2026-12-25T14:05:28Z",
        "cadence": "follow-up",
        "thesis": "The $50,000 wick printed. The close did not.",
        "stakes": "BTC ~$49.7k. Seven closes under $50,000. 24 Dec close $49,181. HY OAS 3.55% on 23 Dec. 25 Dec is not a close. WAIT.",
        "levels": ["$57.7k", "$50.0k", "$49.2k close"],
        "letterId": "2026-12-25-the-fifty-thousand-wick-printed",
        "letterUrl": "/issue?id=2026-12-25-the-fifty-thousand-wick-printed",
        "letterLabel": "Vol. 1 · Issue 40",
        "subscribeHook": "A UTC close back above $50,000 would reopen the round number. A wick is not that close. A close under the 5 December low would be a different sentence. That low is not a door. Charts stay free here; the call moves by email.",
        "sourceNote": "Issue 40 charts use Coinbase Exchange UTC candles for 17–24 December 2026, the 17 December and 24 December closes from Yahoo Finance for the S&P 500, the Nasdaq, and HYG, and FRED BAMLH0A0HYM2 for 16–18 December and 21–23 December. 19 and 20 December are absent from the spread file. 24 December is not in that file. 25 December is a partial UTC day and is not plotted. Educational scenario research; no leverage.",
        "briefs": [
            {
                "id": "btc-fifty-wick-path",
                "asset": "BTC",
                "headline": "The $50,000 wick printed. The close did not.",
                "lede": "Seven completed closes from 18 December through 24 December finished under $50,000. The highest high was 24 December, at $49,926.",
                "bodyHtml": "<p><strong>Fact.</strong> The reclaim test Issue 39 wrote down did not print. No completed high in those seven days traded $50,000.</p><p><strong>Read.</strong> 25 December has traded $50,681. That is not a close. The 5 December low is not a door.</p>",
                "charts": [
                    {
                        "title": "BTC daily range [USD] vs close",
                        "bars": {
                            "label": "Daily high–low range [USD]",
                            "unsigned": True,
                            "data": [
                                [
                                    ms(str(row["date"]) + "T00:00:00+00:00"),
                                    round(float(row["btc_high"]) - float(row["btc_low"]), 2),
                                ]
                                for row in daily
                            ],
                        },
                        "line": {
                            "label": "BTC-USD close [USD]",
                            "data": [
                                [ms(str(row["date"]) + "T00:00:00+00:00"), round(float(row["btc_close"]), 2)]
                                for row in daily
                            ],
                        },
                    }
                ],
            },
            {
                "id": "btc-fifty-wick-cross",
                "asset": "CROSS",
                "headline": "Bitcoin and equities both rose.",
                "lede": "From the 17 December close to the 24 December close, Bitcoin rose 9.85% and the S&P 500 rose 3.26%.",
                "bodyHtml": "<p><strong>Fact.</strong> HYG rose 0.14%. The VIX cash close fell from 20.38 to 14.82.</p><p><strong>Read.</strong> The spread tightened back through 3.76%. The cash indexes, over this window, rose with Bitcoin.</p>",
                "charts": [
                    {
                        "title": "17 Dec close to 24 Dec close [%]",
                        "xMode": "categories",
                        "bars": {
                            "label": "Change from the 17 Dec close to the 24 Dec close [%]",
                            "names": [str(row["name"]) for row in cross],
                            "data": [
                                [
                                    ms("2026-12-24T00:00:00+00:00") + i * CROSS_STEP_MS,
                                    round(float(row["change_pct"]), 2),
                                ]
                                for i, row in enumerate(cross)
                            ],
                        },
                    }
                ],
            },
            {
                "id": "btc-fifty-wick-oas",
                "asset": "HY OAS",
                "headline": "High-yield OAS tightened back through 3.76%.",
                "lede": "16 December printed 3.89%. 17 December printed 3.71%. 23 December printed 3.55%. 24 December is not in the file.",
                "bodyHtml": "<p><strong>Fact.</strong> The 17 December row Issue 39 was missing is now in the file, inside 3.76%.</p><p><strong>Read.</strong> CCC tightened with the high-yield series. A missing 24 December row is not a tighter print.</p>",
                "charts": [
                    {
                        "title": "US high-yield OAS [%]",
                        "line": {
                            "label": "ICE BofA US HY OAS [%]",
                            "data": [
                                [ms(str(row["date"]) + "T00:00:00+00:00"), round(float(row["hy_oas"]), 2)]
                                for row in oas
                            ],
                        },
                    }
                ],
            },
        ],
    }
    PACK.parent.mkdir(parents=True, exist_ok=True)
    PACK.write_text(json.dumps(pack, indent=2) + "\n")
    catalog = json.loads(CATALOG.read_text())
    catalog = [row for row in catalog if row.get("id") != pack["id"]]
    public = {
        k: pack[k]
        for k in (
            "id",
            "date",
            "kicker",
            "title",
            "dek",
            "asOf",
            "cadence",
            "thesis",
            "stakes",
            "levels",
            "letterId",
            "letterUrl",
            "letterLabel",
            "subscribeHook",
            "sourceNote",
        )
    }
    public["packUrl"] = "/charts/packs/2026-12-25-the-fifty-thousand-wick-printed.json"
    catalog.insert(0, public)
    CATALOG.write_text(json.dumps(catalog, indent=2) + "\n")
    print(f"wrote {PACK.relative_to(ROOT)}")


def main() -> None:
    daily = read_csv(DAILY)
    cross = read_csv(CROSS)
    oas = read_csv(OAS)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "chart-btc-fifty-wick-path.svg").write_text(chart_path(daily))
    (OUT / "chart-btc-fifty-wick-cross.svg").write_text(chart_cross(cross))
    (OUT / "chart-btc-fifty-wick-oas.svg").write_text(chart_oas(oas))
    write_pack(daily, cross, oas)
    print("wrote three svgs")


if __name__ == "__main__":
    main()
