#!/usr/bin/env python3
"""Build the publication charts for Paramaribo Letter Issue 41.

Reads the frozen Coinbase, Yahoo, and FRED tables in research/. Does not fetch.
"""

from __future__ import annotations

import csv
import html
import json
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DAILY = ROOT / "research" / "btc-wick-came-back-2027-01-01.csv"
CROSS = ROOT / "research" / "cross-asset-dec24-to-dec31-2026.csv"
OAS = ROOT / "research" / "hy-oas-dec23-to-dec30-2026.csv"
OUT = ROOT / "public" / "images"
PACK = ROOT / "public" / "charts" / "packs" / "2027-01-01-the-wick-came-back.json"
CATALOG = ROOT / "public" / "charts" / "catalog.json"
RETRIEVED = "1 Jan 2027 · 8:01 a.m. CT / 14:01 UTC"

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
        "The wick came back. The close did not.",
        "Daily Coinbase BTC-USD candles from 24 December through 31 December 2026. Every close from 25 December through 31 December is under $50,000. Five of those seven days traded $50,000. 1 January is not plotted.",
        "Coinbase daily UTC candles · 24–31 Dec 2026 · 1 Jan is partial and is not plotted",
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
        if day in {"12-30", "12-31"}:
            lines.append(
                f'<text x="{xx:.1f}" y="{yc - 12:.1f}" class="label" text-anchor="middle">{cl / 1000:.1f}k</text>'
            )
    lines.append(
        f'<text x="{left + 10:.1f}" y="{height - 47}" class="note">30 Dec close $49,949. 31 Dec close $49,316. The 31 Dec high is $51,657. The 5 Dec low is drawn and is not a door. 1 Jan is not plotted.</text>'
    )
    lines.append(
        f'<text x="{left + plot_w:.1f}" y="{height - 22}" class="note" text-anchor="end">Source: Coinbase Exchange · retrieved {esc(RETRIEVED)}</text>'
    )
    lines.append("</svg>")
    return "\n".join(lines)


def chart_cross(rows: list[dict]) -> str:
    width, height = 1200, 740
    left, top, plot_w, plot_h = 110, 108, 980, 510
    y_min, y_max = -4, 2
    lines = start(
        width,
        height,
        "From 24 December to 31 December, Bitcoin was flat and equities fell.",
        "Percent change from the 24 December close to the 31 December close. Bitcoin rose 0.27 percent. The S&P 500, the Nasdaq, and HYG fell.",
        "Close to close · 24 Dec to 31 Dec 2026 · 1 Jan is a US cash holiday",
    )
    panel(lines, left, top, plot_w, plot_h)
    grid(lines, left, top, plot_w, plot_h, [-3, -2, -1, 0, 1], y_min, y_max, lambda v: f"{v:.0f}%")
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
        f'<text x="{left + 10:.1f}" y="{height - 47}" class="note">Bitcoin +0.27%. S&amp;P 500 −2.22%. Nasdaq −2.76%. HYG −1.03%. VIX is a level and is not plotted as a return.</text>'
    )
    lines.append(
        f'<text x="{left + plot_w:.1f}" y="{height - 22}" class="note" text-anchor="end">Source: Coinbase and Yahoo Finance · retrieved {esc(RETRIEVED)}</text>'
    )
    lines.append("</svg>")
    return "\n".join(lines)


def chart_oas(rows: list[dict]) -> str:
    width, height = 1200, 740
    left, top, plot_w, plot_h = 94, 108, 980, 510
    y_min, y_max = 3.45, 3.85
    lines = start(
        width,
        height,
        "High-yield OAS stayed inside 3.76%.",
        "ICE BofA US high-yield option-adjusted spread. 23 December prints 3.55%. 29 December prints 3.51%. 30 December prints 3.56%.",
        "FRED BAMLH0A0HYM2 · 23–30 Dec 2026 · 25–27 Dec are absent · 31 Dec is not in the file",
    )
    panel(lines, left, top, plot_w, plot_h)
    grid(
        lines,
        left,
        top,
        plot_w,
        plot_h,
        [3.51, 3.55, 3.76],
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
        f'<text x="{left + 10:.1f}" y="{height - 47}" class="note">23 Dec 3.55%. 24 Dec 3.53%. 29 Dec 3.51%. 30 Dec 3.56%. 25–27 Dec are absent. 31 Dec is missing.</text>'
    )
    lines.append(
        f'<text x="{left + plot_w:.1f}" y="{height - 22}" class="note" text-anchor="end">Source: FRED BAMLH0A0HYM2 · retrieved {esc(RETRIEVED)}</text>'
    )
    lines.append("</svg>")
    return "\n".join(lines)


def ms(iso: str) -> int:
    return int(datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp() * 1000)


CROSS_STEP_MS = 60 * 60 * 1000


def write_pack(daily: list[dict], cross: list[dict], oas: list[dict]) -> None:
    pack = {
        "id": "2027-01-01-the-wick-came-back",
        "date": "2027-01-01",
        "kicker": "Chart Desk · Issue 41",
        "title": "The wick came back. The close did not.",
        "dek": "Seven closes after 24 December stayed under $50,000. 31 December traded $51,657 and closed at $49,316. High-yield OAS printed 3.56% on 30 December.",
        "asOf": "2027-01-01T14:01:11Z",
        "cadence": "follow-up",
        "thesis": "The wick came back. The close did not.",
        "stakes": "BTC ~$49.5k. Seven closes under $50,000. 31 Dec close $49,316. HY OAS 3.56% on 30 Dec. 1 Jan is not a close. WAIT.",
        "levels": ["$57.7k", "$50.0k", "$49.3k close"],
        "letterId": "2027-01-01-the-wick-came-back",
        "letterUrl": "/issue?id=2027-01-01-the-wick-came-back",
        "letterLabel": "Vol. 1 · Issue 41",
        "subscribeHook": "A UTC close back above $50,000 would reopen the round number. A wick is not that close. A close under the 5 December low would be a different sentence. That low is not a door. Charts stay free here; the call moves by email.",
        "sourceNote": "Issue 41 charts use Coinbase Exchange UTC candles for 24–31 December 2026, the 24 December and 31 December closes from Yahoo Finance for the S&P 500, the Nasdaq, and HYG, and FRED BAMLH0A0HYM2 for 23–24 December and 28–30 December. 25–27 December are absent from the spread file. 31 December is not in that file. 1 January is a partial UTC day and is not plotted. Educational scenario research; no leverage.",
        "briefs": [
            {
                "id": "btc-wick-came-back-path",
                "asset": "BTC",
                "headline": "The wick came back. The close did not.",
                "lede": "Seven completed closes from 25 December through 31 December finished under $50,000. The highest close was 30 December, at $49,949.",
                "bodyHtml": "<p><strong>Fact.</strong> The reclaim test Issue 40 wrote down did not print. Five of those seven days traded $50,000. None closed above it.</p><p><strong>Read.</strong> 31 December traded $51,657 and closed at $49,316. That high is not a close. The 5 December low is not a door.</p>",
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
                "id": "btc-wick-came-back-cross",
                "asset": "CROSS",
                "headline": "Bitcoin was flat. Equities fell.",
                "lede": "From the 24 December close to the 31 December close, Bitcoin rose 0.27% and the S&P 500 fell 2.22%.",
                "bodyHtml": "<p><strong>Fact.</strong> HYG fell 1.03%. The VIX cash close rose from 14.82 to 17.69.</p><p><strong>Read.</strong> The spread stayed inside 3.76%. The cash indexes, over this window, did not stay with Bitcoin.</p>",
                "charts": [
                    {
                        "title": "24 Dec close to 31 Dec close [%]",
                        "xMode": "categories",
                        "bars": {
                            "label": "Change from the 24 Dec close to the 31 Dec close [%]",
                            "names": [str(row["name"]) for row in cross],
                            "data": [
                                [
                                    ms("2026-12-31T00:00:00+00:00") + i * CROSS_STEP_MS,
                                    round(float(row["change_pct"]), 2),
                                ]
                                for i, row in enumerate(cross)
                            ],
                        },
                    }
                ],
            },
            {
                "id": "btc-wick-came-back-oas",
                "asset": "HY OAS",
                "headline": "High-yield OAS stayed inside 3.76%.",
                "lede": "23 December printed 3.55%. 29 December printed 3.51%. 30 December printed 3.56%. 31 December is not in the file.",
                "bodyHtml": "<p><strong>Fact.</strong> The 24 December row Issue 40 was missing is now in the file, inside 3.76%.</p><p><strong>Read.</strong> The 30 December row widened 5 basis points from 29 December and stayed inside 3.76%. A missing 31 December row is not a wider print.</p>",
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
    public["packUrl"] = "/charts/packs/2027-01-01-the-wick-came-back.json"
    catalog.insert(0, public)
    CATALOG.write_text(json.dumps(catalog, indent=2) + "\n")
    print(f"wrote {PACK.relative_to(ROOT)}")


def main() -> None:
    daily = read_csv(DAILY)
    cross = read_csv(CROSS)
    oas = read_csv(OAS)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "chart-btc-wick-came-back-path.svg").write_text(chart_path(daily))
    (OUT / "chart-btc-wick-came-back-cross.svg").write_text(chart_cross(cross))
    (OUT / "chart-btc-wick-came-back-oas.svg").write_text(chart_oas(oas))
    write_pack(daily, cross, oas)
    print("wrote three svgs")


if __name__ == "__main__":
    main()
