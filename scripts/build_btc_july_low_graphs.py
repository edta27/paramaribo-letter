#!/usr/bin/env python3
"""Build the publication charts for Paramaribo Letter Issue 38.

Reads the frozen Coinbase, Yahoo, and Farside tables in research/. Does not fetch.
"""

from __future__ import annotations

import csv
import html
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DAILY = ROOT / "research" / "btc-july-low-2026-12-11.csv"
HOURLY = ROOT / "research" / "btc-dec10-2026-hourly.csv"
CROSS = ROOT / "research" / "cross-asset-dec9-to-dec10-2026.csv"
FLOWS = ROOT / "research" / "farside-btc-dec11-2026.csv"
OUT = ROOT / "public" / "images"
PACK = ROOT / "public" / "charts" / "packs" / "2026-12-11-the-july-low-was-not-reclaimed.json"
CATALOG = ROOT / "public" / "charts" / "catalog.json"
RETRIEVED = "11 Dec 2026 · 8:04 a.m. CT / 14:04 UTC"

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
    y_min, y_max = 38_000, 66_000
    lines = start(
        width,
        height,
        "The July low was not reclaimed.",
        "Daily Coinbase BTC-USD candles from 3 December through 10 December 2026. Every close is under the 1 July low. 9 December closes above $50,000. 10 December closes under it.",
        "Coinbase daily UTC candles · 3–10 Dec 2026 · 11 Dec is partial and is not plotted",
    )
    panel(lines, left, top, plot_w, plot_h)
    grid(
        lines,
        left,
        top,
        plot_w,
        plot_h,
        [40_000, 46_000, 50_000, 58_000, 62_000],
        y_min,
        y_max,
        lambda v: f"${v / 1000:.0f}k",
    )
    for level, label, color in [
        (61_484, "2 Jul close", YELLOW),
        (58_524, "30 Jun close", ACCENT),
        (57_718, "1 Jul low", RED),
        (50_000, "$50,000", CYAN),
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
        if day in {"12-04", "12-09", "12-10"}:
            lines.append(
                f'<text x="{xx:.1f}" y="{yc - 12:.1f}" class="label" text-anchor="middle">{cl / 1000:.1f}k</text>'
            )
    lines.append(
        f'<text x="{left + 10:.1f}" y="{height - 47}" class="note">4 Dec close $45,443. 9 Dec close $50,439. 10 Dec close $46,884. 11 Dec is not plotted.</text>'
    )
    lines.append(
        f'<text x="{left + plot_w:.1f}" y="{height - 22}" class="note" text-anchor="end">Source: Coinbase Exchange · retrieved {esc(RETRIEVED)}</text>'
    )
    lines.append("</svg>")
    return "\n".join(lines)


def chart_hourly(rows: list[dict]) -> str:
    width, height = 1200, 740
    left, top, plot_w, plot_h = 94, 108, 980, 510
    y_min, y_max = 45_000, 52_000
    lines = start(
        width,
        height,
        "$50,000 was lost in the first hour.",
        "Hourly Coinbase BTC-USD candles for 10 December 2026. The candle opens at its high, above $50,000, and closes under it.",
        "Coinbase hourly UTC candles · 10 Dec 00:00 through 23:00 · 11 Dec is not plotted",
    )
    panel(lines, left, top, plot_w, plot_h)
    grid(
        lines,
        left,
        top,
        plot_w,
        plot_h,
        [46_000, 48_000, 50_000],
        y_min,
        y_max,
        lambda v: f"${v / 1000:.0f}k",
    )
    yy = y_pos(50_000, y_min, y_max, top, plot_h)
    lines.append(
        f'<line x1="{left:.1f}" y1="{yy:.1f}" x2="{left + plot_w:.1f}" y2="{yy:.1f}" stroke="{CYAN}" stroke-width="1.4" stroke-dasharray="7 5"/>'
    )
    lines.append(
        f'<text x="{left + plot_w + 8:.1f}" y="{yy + 4:.1f}" class="label" fill="{CYAN}">$50,000</text>'
    )
    candle_w = 14
    for i, row in enumerate(rows):
        xx = x_pos(i, len(rows), left + 24, plot_w - 80)
        op, hi, lo, cl = (
            float(row["open"]),
            float(row["high"]),
            float(row["low"]),
            float(row["close"]),
        )
        color = GREEN if cl >= op else RED
        yl, yh = y_pos(lo, y_min, y_max, top, plot_h), y_pos(hi, y_min, y_max, top, plot_h)
        yo, yc = y_pos(op, y_min, y_max, top, plot_h), y_pos(cl, y_min, y_max, top, plot_h)
        lines.append(
            f'<line x1="{xx:.1f}" y1="{yh:.1f}" x2="{xx:.1f}" y2="{yl:.1f}" stroke="{color}" stroke-width="1.4"/>'
        )
        lines.append(
            f'<rect x="{xx - candle_w / 2:.1f}" y="{min(yo, yc):.1f}" width="{candle_w}" height="{max(abs(yc - yo), 2):.1f}" fill="{color}" opacity="0.92"/>'
        )
        hour = str(row["time"])[11:13]
        if hour in {"00", "08", "13", "15", "23"}:
            lines.append(
                f'<text x="{xx:.1f}" y="{top + plot_h + 28:.1f}" class="axis" text-anchor="middle">{esc(hour)}</text>'
            )
    lines.append(
        f'<text x="{left + 10:.1f}" y="{height - 47}" class="note">00:00 UTC low $49,710. 23:00 UTC low $46,651. Close $46,884. The 1 July low is above this frame. Hours are UTC.</text>'
    )
    lines.append(
        f'<text x="{left + plot_w:.1f}" y="{height - 22}" class="note" text-anchor="end">Source: Coinbase Exchange · retrieved {esc(RETRIEVED)}</text>'
    )
    lines.append("</svg>")
    return "\n".join(lines)


def chart_cross(rows: list[dict]) -> str:
    width, height = 1200, 740
    left, top, plot_w, plot_h = 110, 108, 980, 510
    y_min, y_max = -10, 2
    lines = start(
        width,
        height,
        "On 10 December, equities went with Bitcoin.",
        "Percent change from the 9 December close to the 10 December close. Bitcoin, the S&P 500, the Nasdaq, and HYG all fell.",
        "Close to close · 9 Dec to 10 Dec 2026 · 11 Dec is not a completed cash session",
    )
    panel(lines, left, top, plot_w, plot_h)
    grid(lines, left, top, plot_w, plot_h, [-8, -4, 0], y_min, y_max, lambda v: f"{v:.0f}%")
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
        lines.append(
            f'<text x="{xx + bar_w / 2:.1f}" y="{y1 - 10:.1f}" class="label" text-anchor="middle">{value:+.2f}%</text>'
        )
    lines.append(
        f'<text x="{left + 10:.1f}" y="{height - 47}" class="note">Bitcoin −7.05%. S&amp;P 500 −2.91%. Nasdaq −3.03%. HYG −0.51%. VIX is a level and is not plotted as a return.</text>'
    )
    lines.append(
        f'<text x="{left + plot_w:.1f}" y="{height - 22}" class="note" text-anchor="end">Source: Coinbase and Yahoo Finance · retrieved {esc(RETRIEVED)}</text>'
    )
    lines.append("</svg>")
    return "\n".join(lines)


def chart_flows(rows: list[dict]) -> str:
    width, height = 1200, 740
    left, top, plot_w, plot_h = 110, 108, 980, 510
    y_min, y_max = -800, 500
    lines = start(
        width,
        height,
        "Three inflow days, then −$40.8 million.",
        "US spot Bitcoin ETF net flows. 4 December is an outflow. 7, 8 and 9 December are inflows. 10 December is a small outflow. 11 December is not plotted.",
        "Farside Investors · completed US sessions · 5 and 6 Dec are absent · 11 Dec is dashes",
    )
    panel(lines, left, top, plot_w, plot_h)
    grid(lines, left, top, plot_w, plot_h, [-600, -300, 0, 300], y_min, y_max, lambda v: f"{v:.0f}")
    zero = y_pos(0, y_min, y_max, top, plot_h)
    lines.append(
        f'<line x1="{left:.1f}" y1="{zero:.1f}" x2="{left + plot_w:.1f}" y2="{zero:.1f}" stroke="{TEXT}" stroke-width="1.2"/>'
    )
    bar_w = 48
    span = plot_w - 40
    for i, row in enumerate(rows):
        value = float(row["total_usd_m"])
        xx = left + 20 + (i + 0.5) * span / len(rows) - bar_w / 2
        y1 = y_pos(value, y_min, y_max, top, plot_h)
        color = GREEN if value >= 0 else RED
        lines.append(
            f'<rect x="{xx:.1f}" y="{min(zero, y1):.1f}" width="{bar_w}" height="{max(abs(y1 - zero), 1.5):.1f}" fill="{color}" opacity="0.9"/>'
        )
        day = str(row["date"])[5:]
        lines.append(
            f'<text x="{xx + bar_w / 2:.1f}" y="{top + plot_h + 28:.1f}" class="axis" text-anchor="middle">{esc(day)}</text>'
        )
    lines.append(
        f'<text x="{left + 10:.1f}" y="{height - 47}" class="note">3 Dec −$715.6 million, already in Issue 37. 4 Dec −$535.7 million. 8 Dec +$418.2 million. 11 Dec is not a zero.</text>'
    )
    lines.append(
        f'<text x="{left + plot_w:.1f}" y="{height - 22}" class="note" text-anchor="end">Source: Farside Investors · retrieved {esc(RETRIEVED)}</text>'
    )
    lines.append("</svg>")
    return "\n".join(lines)


def ms(iso: str) -> int:
    return int(datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp() * 1000)


def write_pack(daily: list[dict], hourly: list[dict], cross: list[dict], flows: list[dict]) -> None:
    def series(rows, time_key, value_key):
        out = []
        for row in rows:
            value = row[value_key]
            out.append([ms(str(row[time_key])), None if value is None else round(float(value), 2)])
        return out

    pack = {
        "id": "2026-12-11-the-july-low-was-not-reclaimed",
        "date": "2026-12-11",
        "kicker": "Chart Desk · Issue 38",
        "title": "The July low was not reclaimed. Credit widened.",
        "dek": "Seven closes stayed under $57,717.55. 9 December closed at $50,439. 10 December closed at $46,884. High-yield OAS printed 3.65% on 9 December.",
        "asOf": "2026-12-11T14:04:31Z",
        "cadence": "follow-up",
        "thesis": "The July low was not reclaimed. Credit widened. $50,000 lasted one close.",
        "stakes": "BTC ~$46.5k. Seven closes under the 1 July low. 9 Dec close $50,439. 10 Dec close $46,884. HY OAS 3.65% on 9 Dec. 11 Dec is not a close. WAIT.",
        "levels": ["$58.5k", "~$57.7k", "$50.0k", "$46.9k close"],
        "letterId": "2026-12-11-the-july-low-was-not-reclaimed",
        "letterUrl": "/issue?id=2026-12-11-the-july-low-was-not-reclaimed",
        "letterLabel": "Vol. 1 · Issue 38",
        "subscribeHook": "A UTC close back above $50,000, or a completed close that stays under it, updates the sequence. A close above the 1 July low would reopen that door. Charts stay free here; the call moves by email.",
        "sourceNote": "Issue 38 charts use Coinbase Exchange UTC candles (daily 3–10 Dec 2026; hourly 10 Dec), the 9 December and 10 December closes from Yahoo Finance for the S&P 500, the Nasdaq, and HYG, and Farside Investors US-session ETF flows for 3 Dec and 4 Dec plus 7–10 Dec. 5 and 6 December are absent. 11 December is a partial UTC day, and its Farside fund cells are dashes. The 0.0 in that row’s total cell is not used. Educational scenario research; no leverage.",
        "briefs": [
            {
                "id": "btc-july-path",
                "asset": "BTC",
                "headline": "The July low was not reclaimed.",
                "lede": "Seven completed closes after 3 December finished under $57,717.55. 9 December closed at $50,439. 10 December closed at $46,884.",
                "bodyHtml": "<p><strong>Fact.</strong> The reclaim test Issue 37 wrote down failed. No high in those seven days traded the 1 July low.</p><p><strong>Read.</strong> 11 December has traded $46,160. That is not a close. The 5 December low is not a door.</p>",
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
                            "data": series(
                                [{**row, "time": str(row["date"]) + "T00:00:00+00:00"} for row in daily],
                                "time",
                                "btc_close",
                            ),
                        },
                    }
                ],
            },
            {
                "id": "btc-july-hours",
                "asset": "BTC · 10 DEC 2026",
                "headline": "$50,000 was lost in the first hour.",
                "lede": "10 December opened at $50,437.22 and closed at $46,884.03.",
                "bodyHtml": "<p><strong>Fact.</strong> The 00:00 UTC hour low was $49,710.45. That hour is 6:00 p.m. Central on 9 December.</p><p><strong>Read.</strong> The give-back of $50,000 was a completed UTC close, and it started before the cash open.</p>",
                "charts": [
                    {
                        "title": "BTC hourly range [USD] vs close · 10 Dec 2026",
                        "bars": {
                            "label": "Hourly high–low range [USD]",
                            "unsigned": True,
                            "data": [
                                [ms(str(row["time"])), round(float(row["high"]) - float(row["low"]), 2)]
                                for row in hourly
                            ],
                        },
                        "line": {
                            "label": "BTC-USD hourly close [USD]",
                            "data": series(hourly, "time", "close"),
                        },
                    }
                ],
            },
            {
                "id": "btc-july-cross",
                "asset": "CROSS-ASSET · 9–10 DEC",
                "headline": "On 10 December, equities went with Bitcoin.",
                "lede": "From the 9 December close to the 10 December close, Bitcoin fell 7.05% and the S&P 500 fell 2.91%.",
                "bodyHtml": "<p><strong>Fact.</strong> HYG fell 0.51%. The 10 December high-yield OAS row is not in the file.</p><p><strong>Read.</strong> One cash session is not a credit-spread confirmation.</p>",
                "charts": [
                    {
                        "title": "9 Dec close to 10 Dec close [%]",
                        "bars": {
                            "label": "Change from the 9 Dec close to the 10 Dec close [%]",
                            "data": [
                                [ms("2026-12-10T00:00:00+00:00") + i, round(float(row["change_pct"]), 2)]
                                for i, row in enumerate(cross)
                            ],
                        },
                    }
                ],
            },
            {
                "id": "btc-july-flows",
                "asset": "US SPOT BTC ETF",
                "headline": "Three inflow days, then −$40.8 million.",
                "lede": "4 December was −$535.7 million. 7 through 9 December summed to +$809.3 million. 10 December was −$40.8 million.",
                "bodyHtml": "<p><strong>Fact.</strong> 10 December’s IBIT cell is +$40.8 million. The net outflow is not an IBIT day.</p><p><strong>Read.</strong> Weekend blanks are not zeroes. An unfinished 0.0 is not a flow.</p>",
                "charts": [
                    {
                        "title": "US spot Bitcoin ETF net flow [US$ millions]",
                        "bars": {
                            "label": "Net flow [US$ millions]",
                            "data": [
                                [ms(str(row["date"]) + "T00:00:00+00:00"), round(float(row["total_usd_m"]), 1)]
                                for row in flows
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
    public["packUrl"] = "/charts/packs/2026-12-11-the-july-low-was-not-reclaimed.json"
    catalog.insert(0, public)
    CATALOG.write_text(json.dumps(catalog, indent=2) + "\n")
    print(f"wrote {PACK.relative_to(ROOT)}")


def main() -> None:
    daily = read_csv(DAILY)
    hourly = read_csv(HOURLY)
    cross = read_csv(CROSS)
    flows = read_csv(FLOWS)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "chart-btc-july-path.svg").write_text(chart_path(daily))
    (OUT / "chart-btc-july-hours.svg").write_text(chart_hourly(hourly))
    (OUT / "chart-btc-july-cross.svg").write_text(chart_cross(cross))
    (OUT / "chart-btc-july-flows.svg").write_text(chart_flows(flows))
    write_pack(daily, hourly, cross, flows)
    print("wrote four svgs")


if __name__ == "__main__":
    main()
