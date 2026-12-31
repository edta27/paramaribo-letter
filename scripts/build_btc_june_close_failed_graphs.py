#!/usr/bin/env python3
"""Build the publication charts for Paramaribo Letter Issue 37.

Reads the frozen Coinbase and Farside tables in research/. Does not fetch.
"""

from __future__ import annotations

import csv
import html
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DAILY = ROOT / "research" / "btc-june-close-failed-2026-12-04.csv"
HOURLY = ROOT / "research" / "btc-dec3-2026-hourly.csv"
CROSS = ROOT / "research" / "cross-asset-dec2-to-dec3-2026.csv"
FLOWS = ROOT / "research" / "farside-btc-dec4-2026.csv"
OUT = ROOT / "public" / "images"
PACK = ROOT / "public" / "charts" / "packs" / "2026-12-04-the-june-close-failed.json"
CATALOG = ROOT / "public" / "charts" / "catalog.json"
RETRIEVED = "4 Dec 2026 · 8:04 a.m. CT / 14:04 UTC"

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
    y_min, y_max = 48_000, 66_000
    lines = start(
        width,
        height,
        "June's close failed on 3 December.",
        "Daily Coinbase BTC-USD candles from 26 November through 3 December 2026. 2 December closes above the 30 June close. 3 December closes under it and under the 1 July low.",
        "Coinbase daily UTC candles · 26 Nov–3 Dec 2026 · 4 Dec is partial and is not plotted",
    )
    panel(lines, left, top, plot_w, plot_h)
    grid(
        lines,
        left,
        top,
        plot_w,
        plot_h,
        [50_000, 54_000, 58_000, 62_000],
        y_min,
        y_max,
        lambda v: f"${v / 1000:.0f}k",
    )
    for level, label, color in [
        (61_484, "2 Jul close", YELLOW),
        (58_524, "30 Jun close", ACCENT),
        (57_718, "1 Jul low", RED),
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
        xx = x_pos(i, len(rows), left + 50, plot_w - 140)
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
        if day in {"12-02", "12-03"}:
            lines.append(
                f'<text x="{xx:.1f}" y="{yc - 12:.1f}" class="label" text-anchor="middle">{cl / 1000:.1f}k</text>'
            )
    lines.append(
        f'<text x="{left + 10:.1f}" y="{height - 47}" class="note">2 Dec closed above the 30 June close. 3 Dec close $52,753. 4 Dec is not plotted.</text>'
    )
    lines.append(
        f'<text x="{left + plot_w:.1f}" y="{height - 22}" class="note" text-anchor="end">Source: Coinbase Exchange · retrieved {esc(RETRIEVED)}</text>'
    )
    lines.append("</svg>")
    return "\n".join(lines)


def chart_hourly(rows: list[dict]) -> str:
    width, height = 1200, 740
    left, top, plot_w, plot_h = 94, 108, 980, 510
    y_min, y_max = 49_000, 61_000
    lines = start(
        width,
        height,
        "The low was $50,730. The close was $52,753.",
        "Hourly Coinbase BTC-USD candles for 3 December 2026. The June close breaks in the 05:00 UTC hour. The day closes under it.",
        "Coinbase hourly UTC candles · 3 Dec 00:00 through 23:00 · 4 Dec is not plotted",
    )
    panel(lines, left, top, plot_w, plot_h)
    grid(
        lines,
        left,
        top,
        plot_w,
        plot_h,
        [50_000, 54_000, 58_000],
        y_min,
        y_max,
        lambda v: f"${v / 1000:.0f}k",
    )
    for level, label, color in [
        (58_524, "30 Jun close", ACCENT),
        (57_718, "1 Jul low", RED),
    ]:
        yy = y_pos(level, y_min, y_max, top, plot_h)
        lines.append(
            f'<line x1="{left:.1f}" y1="{yy:.1f}" x2="{left + plot_w:.1f}" y2="{yy:.1f}" stroke="{color}" stroke-width="1.4" stroke-dasharray="7 5"/>'
        )
        lines.append(
            f'<text x="{left + plot_w + 8:.1f}" y="{yy + 4:.1f}" class="label" fill="{color}">{label}</text>'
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
        if hour in {"00", "05", "09", "12", "16", "23"}:
            lines.append(
                f'<text x="{xx:.1f}" y="{top + plot_h + 28:.1f}" class="axis" text-anchor="middle">{esc(hour)}</text>'
            )
    lines.append(
        f'<text x="{left + 10:.1f}" y="{height - 47}" class="note">05:00 UTC low $56,730. 12:00 UTC low $50,730. 23:00 UTC close $52,753. Hours are UTC.</text>'
    )
    lines.append(
        f'<text x="{left + plot_w:.1f}" y="{height - 22}" class="note" text-anchor="end">Source: Coinbase Exchange · retrieved {esc(RETRIEVED)}</text>'
    )
    lines.append("</svg>")
    return "\n".join(lines)


def chart_cross(rows: list[dict]) -> str:
    width, height = 1200, 740
    left, top, plot_w, plot_h = 110, 108, 980, 510
    y_min, y_max = -12, 4
    lines = start(
        width,
        height,
        "Bitcoin fell. The S&P 500 did not.",
        "Percent change from the 2 December close to the 3 December close. Bitcoin fell. The S&P 500, the Nasdaq, and HYG did not.",
        "Close to close · 2 Dec to 3 Dec 2026 · 4 Dec is not a completed cash session",
    )
    panel(lines, left, top, plot_w, plot_h)
    grid(lines, left, top, plot_w, plot_h, [-10, -5, 0], y_min, y_max, lambda v: f"{v:.0f}%")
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
        f'<text x="{left + 10:.1f}" y="{height - 47}" class="note">Bitcoin −10.37%. S&amp;P 500 +0.06%. Nasdaq +0.34%. HYG 0.00%. VIX is a level and is not plotted as a return.</text>'
    )
    lines.append(
        f'<text x="{left + plot_w:.1f}" y="{height - 22}" class="note" text-anchor="end">Source: Coinbase and Yahoo Finance · retrieved {esc(RETRIEVED)}</text>'
    )
    lines.append("</svg>")
    return "\n".join(lines)


def chart_flows(rows: list[dict]) -> str:
    width, height = 1200, 740
    left, top, plot_w, plot_h = 110, 108, 980, 510
    y_min, y_max = -800, 300
    lines = start(
        width,
        height,
        "3 December is −$715.6 million.",
        "US spot Bitcoin ETF net flows. 2 December is an inflow. 3 December is an outflow. 4 December is dashes and is not plotted.",
        "Farside Investors · completed US sessions · 26 Nov is absent · weekends are absent",
    )
    panel(lines, left, top, plot_w, plot_h)
    grid(lines, left, top, plot_w, plot_h, [-600, -300, 0], y_min, y_max, lambda v: f"{v:.0f}")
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
        f'<text x="{left + 10:.1f}" y="{height - 47}" class="note">3 Dec −$715.6 million. 2 Dec +$190.2 million. 26 Nov is absent. 4 Dec is dashes and is not a zero.</text>'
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
        "id": "2026-12-04-the-june-close-failed",
        "date": "2026-12-04",
        "kicker": "Chart Desk · Issue 37",
        "title": "June's close failed. Credit tightened.",
        "dek": "3 December closed at $52,753, under the 30 June close and under the 1 July low. High-yield OAS printed 3.48% on 2 December.",
        "asOf": "2026-12-04T14:04:36Z",
        "cadence": "follow-up",
        "thesis": "June's close failed. Credit tightened. The tail door failed on the same close.",
        "stakes": "BTC ~$52.0k. 3 Dec close $52,753, under 30 June and under the 1 July low. HY OAS 3.48% on 2 Dec. 4 Dec is not a close. WAIT.",
        "levels": ["$61.5k", "$58.5k", "~$57.7k", "$52.8k close"],
        "letterId": "2026-12-04-the-june-close-failed",
        "letterUrl": "/issue?id=2026-12-04-the-june-close-failed",
        "letterLabel": "Vol. 1 · Issue 37",
        "subscribeHook": "A UTC close back above the 30 June close, or a completed close that stays under the 1 July low, updates the sequence. Charts stay free here; the call moves by email.",
        "sourceNote": "Issue 37 charts use Coinbase Exchange UTC candles (daily 26 Nov–3 Dec 2026; hourly 3 Dec), the 2 December and 3 December closes from Yahoo Finance for the S&P 500, the Nasdaq, and HYG, and Farside Investors US-session ETF flows for 20 Nov–3 Dec. 26 November is absent. Weekend blanks are not zeroes. 4 December is a partial UTC day and an incomplete Farside row. Educational scenario research; no leverage.",
        "briefs": [
            {
                "id": "btc-june-path",
                "asset": "BTC",
                "headline": "June's close failed on 3 December.",
                "lede": "2 December closed at $58,857, above the 30 June close. 3 December closed at $52,753, under it and under the 1 July low.",
                "bodyHtml": "<p><strong>Fact.</strong> The close Issue 36 named as the next test failed. The tail door failed on the same candle.</p><p><strong>Read.</strong> 4 December has traded $50,001. That is not a close.</p>",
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
                "id": "btc-june-hours",
                "asset": "BTC · 3 DEC 2026",
                "headline": "The low was $50,730. The close was $52,753.",
                "lede": "The 30 June close breaks in the 05:00 UTC hour. The UTC close stays under it.",
                "bodyHtml": "<p><strong>Fact.</strong> The 1 July low was lost on the close, not only on a wick.</p><p><strong>Read.</strong> Acceptance, in the rule this letter inherited, is a UTC close. The close was $52,753.</p>",
                "charts": [
                    {
                        "title": "BTC hourly range [USD] vs close · 3 Dec 2026",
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
                "id": "btc-june-cross",
                "asset": "CROSS-ASSET · 2–3 DEC",
                "headline": "Bitcoin fell. The S&P 500 did not.",
                "lede": "From the 2 December close to the 3 December close, Bitcoin fell 10.37% and the S&P 500 rose 0.06%.",
                "bodyHtml": "<p><strong>Fact.</strong> HYG was unchanged on the day. The latest high-yield OAS print is 2 December, at 3.48%.</p><p><strong>Read.</strong> The 3 December OAS row is not in the file.</p>",
                "charts": [
                    {
                        "title": "2 Dec close to 3 Dec close [%]",
                        "bars": {
                            "label": "Change from the 2 Dec close to the 3 Dec close [%]",
                            "data": [
                                [ms("2026-12-03T00:00:00+00:00") + i, round(float(row["change_pct"]), 2)]
                                for i, row in enumerate(cross)
                            ],
                        },
                    }
                ],
            },
            {
                "id": "btc-june-flows",
                "asset": "US SPOT BTC ETF",
                "headline": "3 December is −$715.6 million.",
                "lede": "2 December was +$190.2 million. 3 December was −$715.6 million. 4 December is dashes.",
                "bodyHtml": "<p><strong>Fact.</strong> The table minimum for the total column is still a larger outflow on another day.</p><p><strong>Read.</strong> An unfinished zero is not a flow.</p>",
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
    public["packUrl"] = "/charts/packs/2026-12-04-the-june-close-failed.json"
    catalog.insert(0, public)
    CATALOG.write_text(json.dumps(catalog, indent=2) + "\n")
    print(f"wrote {PACK.relative_to(ROOT)}")


def main() -> None:
    daily = read_csv(DAILY)
    hourly = read_csv(HOURLY)
    cross = read_csv(CROSS)
    flows = read_csv(FLOWS)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "chart-btc-june-path.svg").write_text(chart_path(daily))
    (OUT / "chart-btc-june-hours.svg").write_text(chart_hourly(hourly))
    (OUT / "chart-btc-june-cross.svg").write_text(chart_cross(cross))
    (OUT / "chart-btc-june-flows.svg").write_text(chart_flows(flows))
    write_pack(daily, hourly, cross, flows)
    print("wrote four svgs")


if __name__ == "__main__":
    main()
