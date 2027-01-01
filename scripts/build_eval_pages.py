#!/usr/bin/env python3
"""Publish the two repository-only model evaluations as static research pages.

Reads committed JSON results. Writes public HTML, JSON copies, and CSV tables.
Does not change models, scores, forecasts, ledgers, or public/catalog.json.
"""

from __future__ import annotations

import csv
import html
import json
import shutil
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / "public"
SITE = "https://www.paramariboletter.com"
GH = "https://github.com/edta27/paramaribo-letter"
TAIL_JSON = ROOT / "docs" / "audits" / "controller-tail-risk-oos-results.json"
EMILY_JSON = ROOT / "docs" / "audits" / "emily-vulnerability-index-eval-results.json"

TAIL_METHODS = (
    ("audit_gbm90", "Audit 90-day GBM median / quantiles"),
    ("fi_ln_blend", "FI-LN-1 blended vol"),
    ("fi_fhs", "FI-FHS-1 close-path minima"),
    ("fi_ensemble", "FI ensemble"),
    ("hs_365", "Historical simulation, 365 days"),
    ("ewma_normal", "EWMA normal"),
    ("student_t_df5", "Student-t, df = 5"),
    ("naive_worst_12w", "Naive last 12-week worst drop"),
)
CLOSE_METHODS = (
    ("fi_ln_blend", "FI-LN-1"),
    ("fi_fhs", "FI-FHS-1"),
    ("fi_ensemble", "FI ensemble"),
    ("hs_365", "Historical simulation, 365 days"),
    ("student_t_df5", "Student-t, df = 5"),
)


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _round(value, digits: int) -> str:
    quant = Decimal("1") if digits == 0 else Decimal("0." + "0" * (digits - 1) + "1")
    return str(Decimal(str(value)).quantize(quant, rounding=ROUND_HALF_UP))


def pct(value, digits: int = 1) -> str:
    if value is None:
        return "n/a"
    return f"{_round(100 * float(value), digits)}%"


def num(value, digits: int = 2) -> str:
    if value is None:
        return "n/a"
    return _round(value, digits)


def mae(value, ci=None) -> str:
    if value is None:
        return "n/a"
    text = f"{float(value):.2f}%"
    if ci and ci[0] is not None and ci[1] is not None:
        text += f" [{float(ci[0]):.2f}, {float(ci[1]):.2f}]"
    return text


def pinball(block) -> str:
    if not block or block.get("mean") is None:
        return "n/a"
    text = f"{float(block['mean']):.4f}"
    ci = block.get("ci95")
    if ci and ci[0] is not None:
        text += f" [{float(ci[0]):.4f}, {float(ci[1]):.4f}]"
    return text


def coverage(method: dict, q: str) -> str:
    block = (method.get("coverage") or {}).get(q) or {}
    empirical = block.get("empirical")
    if empirical is None:
        return "n/a"
    text = pct(empirical)
    ci = block.get("block_ci95")
    if ci and ci[0] is not None:
        text += f" [{pct(ci[0])}, {pct(ci[1])}]"
    return text


def esc(value) -> str:
    return html.escape(str(value), quote=True)


def td(value, css: str = "") -> str:
    attr = f' class="{css}"' if css else ""
    return f"<td{attr}>{esc(value)}</td>"


def table(headers: list[str], rows: list[list[str]], small: bool = False, wrap: bool = False) -> str:
    classes = []
    if small:
        classes.append("small")
    if wrap:
        classes.append("wrap")
    cls = f' class="{" ".join(classes)}"' if classes else ""
    head = "".join(f"<th>{esc(h)}</th>" for h in headers)
    body = []
    for row in rows:
        cells = "".join(cell if cell.startswith("<td") else td(cell) for cell in row)
        miss = ' class="miss-row"' if any('class="miss"' in c for c in row) else ""
        body.append(f"<tr{miss}>{cells}</tr>")
    return (
        f'<div class="scroll" tabindex="0"><table{cls}><thead><tr>{head}</tr></thead>'
        f"<tbody>{''.join(body)}</tbody></table></div>"
    )


def page_shell(
    *,
    slug: str,
    title: str,
    description: str,
    og_description: str,
    nav: str,
    body: str,
) -> str:
    canonical = f"{SITE}/{slug}"
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{esc(title)} · The Paramaribo Letter</title>
  <meta name="description" content="{esc(description)}" />
  <link rel="canonical" href="{canonical}" />
  <meta property="og:type" content="article" />
  <meta property="og:site_name" content="The Paramaribo Letter" />
  <meta property="og:title" content="{esc(title)} · The Paramaribo Letter" />
  <meta property="og:description" content="{esc(og_description)}" />
  <meta property="og:url" content="{canonical}" />
  <meta property="og:image" content="{SITE}/images/masthead.png" />
  <meta name="twitter:card" content="summary_large_image" />
  <link rel="icon" href="/favicon.svg" type="image/svg+xml" />
  <link rel="icon" href="/favicon-32.png" type="image/png" sizes="32x32" />
  <link rel="apple-touch-icon" href="/apple-touch-icon.png" />
  <link rel="stylesheet" href="/styles.css" />
  <script>
    try {{
      var t = localStorage.getItem("paramaribo-theme");
      document.documentElement.dataset.theme = t === "light" ? "light" : "dark";
    }} catch (e) {{
      document.documentElement.dataset.theme = "dark";
    }}
  </script>
  <script>
    window.va = window.va || function () {{ (window.vaq = window.vaq || []).push(arguments); }};
  </script>
  <script defer src="/_vercel/insights/script.js"></script>
  <script defer src="/clarity.js"></script>
  <style>
    .weekly-audit {{ max-width: 960px; line-height: 1.58; font-size: 16px; }}
    .weekly-audit .chart-jump-nav {{ flex-wrap: wrap; max-width: 100%; }}
    .weekly-audit .emily-hero .lede {{ margin-bottom: 0; }}
    .weekly-audit .study h2 {{ font: 600 clamp(23px, 4vw, 31px)/1.2 var(--serif); letter-spacing: -.025em; margin: 32px 0 12px; }}
    .weekly-audit .study h3 {{ font: 600 20px/1.3 var(--serif); margin: 22px 0 10px; }}
    .weekly-audit .study p, .weekly-audit .study li {{ margin: 10px 0 16px; max-width: 80ch; color: var(--text-2); }}
    .weekly-audit .study .caption {{ font-size: 14px; color: var(--mute); }}
    .weekly-audit .study aside {{ padding: 15px 20px; border-left: 3px solid #c66123; background: color-mix(in srgb, #cf7827 10%, var(--base)); }}
    .weekly-audit .scroll {{ overflow-x: auto; border-radius: var(--radius); border: 1px solid var(--stroke); background: var(--base); }}
    .weekly-audit table {{ font-variant-numeric: tabular-nums; border-collapse: collapse; width: 100%; white-space: nowrap; font-size: 14px; }}
    .weekly-audit td, .weekly-audit th {{ text-align: right; padding: 11px 14px; border-bottom: 1px solid var(--stroke); vertical-align: top; }}
    .weekly-audit table.wrap {{ white-space: normal; }}
    .weekly-audit table.wrap td, .weekly-audit table.wrap th {{ text-align: left; }}
    .weekly-audit table.wrap td:first-child, .weekly-audit table.wrap th:first-child {{ min-width: 10ch; }}
    .weekly-audit th {{ font-size: 13px; background: var(--raised); }}
    .weekly-audit td:first-child, .weekly-audit th:first-child {{ text-align: left; }}
    .weekly-audit tbody tr:last-child td {{ border: none; }}
    .weekly-audit td.miss {{ color: #ffbc8b; background: #462b1a; }}
    [data-theme="light"] .weekly-audit td.miss {{ color: #933a0b; background: #fff1de; }}
    .weekly-audit .small td {{ font-size: 13px; padding: 7px 10px; }}
    .weekly-audit ol, .weekly-audit ul {{ padding-inline-start: 22px; max-width: 80ch; }}
    .weekly-audit li {{ margin-bottom: 10px; }}
    .weekly-audit .study footer {{ border-top: 1px solid var(--stroke); margin-top: 20px; padding: 20px 0; }}
    .weekly-audit .study a {{ color: var(--accent); text-underline-offset: 3px; }}
    .weekly-audit code {{ font-size: 0.92em; }}
    @media (max-width: 650px) {{
      .weekly-audit td, .weekly-audit th {{ padding: 8px; }}
      .weekly-audit .study {{ font-size: 15px; }}
      .weekly-audit .small td {{ padding: 6px; }}
    }}
    @media print {{
      .portal-side, .portal-top, .weekly-audit nav, .site {{ display: none !important; }}
      .is-portal .portal-stage {{ margin: 0; width: 100%; padding: 0; }}
      .weekly-audit .scroll {{ overflow: visible; }}
      .weekly-audit table :is(td,th) {{ font-size: 9pt; padding: 3px; }}
      .weekly-audit :is(tr,aside) {{ break-inside: avoid; }}
    }}
  </style>
</head>
<body class="emily-page-shell" data-nav="emily">
  <div class="portal-stage wrap">
    <main class="emily-page weekly-audit">
      <nav class="chart-jump-nav emily-jump-nav" aria-label="Forecast research">
        {nav}
      </nav>
      <article>
        {body}
      </article>
      <p class="disclaimer">For educational purposes only. These evaluation results are uncertain and do not constitute financial advice. No live model, score, or forecast was changed.</p>
    </main>
    <footer class="site">
      <div>© The Paramaribo Letter</div>
      <div><a href="/">Research</a> · <a href="/emily">Emily</a> · <a href="/forecast-intelligence">Forecast Intelligence</a> · <a href="/research-data">Research data</a></div>
    </footer>
  </div>
  <script src="/shell.js"></script>
</body>
</html>
"""


def write_csv(path: Path, headers: list[str], rows: list[list]) -> None:
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(headers)
        writer.writerows(rows)
    print(f"wrote {path.relative_to(ROOT)}")


def copy_json(src: Path, dest_name: str) -> None:
    dest = PUBLIC / dest_name
    shutil.copyfile(src, dest)
    print(f"wrote {dest.relative_to(ROOT)}")


def method_row(label: str, method: dict, include_tail: bool = True) -> list[str]:
    row = [
        label,
        mae(method.get("point_mae_pct"), method.get("point_mae_ci95")),
        coverage(method, "0.05"),
    ]
    if include_tail:
        row.append(coverage(method, "0.2"))
        row.append(pinball((method.get("pinball_log") or {}).get("0.05")))
        prob = method.get("drawdown_prob_20") or {}
        row.append(pct(prob.get("mean_p")) if prob.get("n") else "n/a")
        row.append(num(prob.get("brier"), 4) if prob.get("n") else "n/a")
    else:
        row.append(pinball((method.get("pinball_log") or {}).get("0.05")))
    return row


def write_tail_csvs(data: dict) -> None:
    crash_rows = []
    for asset in ("PENGU", "BTC"):
        for week in data["diagnosis"][asset]["weeks"]:
            crash_rows.append(
                [
                    asset,
                    week["week_start"],
                    week["origin"],
                    week["spot"],
                    week["model_median"],
                    week["model_q20"],
                    week["actual_low"],
                    week["drop_pct"],
                    week["signed_pct_error"],
                    week["q20_breached"],
                    week["tail20"],
                    week["vol_ratio_window_to_90d"],
                ]
            )
    write_csv(
        PUBLIC / "controller-tail-risk-oos-crash-weeks.csv",
        [
            "asset",
            "week_start",
            "origin",
            "monday_close",
            "model_median",
            "model_q20",
            "actual_low",
            "drop_pct",
            "signed_pct_error",
            "q20_breached",
            "tail20",
            "vol_ratio_window_to_90d",
        ],
        crash_rows,
    )

    score_rows = []
    for kind, use_lows in (("weekly_low_intraday", True), ("weekly_low_close", False)):
        for asset in ("BTC", "PENGU"):
            for segment in ("development", "test"):
                block = data["evaluation"][kind][asset]["segments"][segment]
                for key, method in block["methods"].items():
                    cov05 = (method.get("coverage") or {}).get("0.05") or {}
                    cov20 = (method.get("coverage") or {}).get("0.2") or {}
                    pb = (method.get("pinball_log") or {}).get("0.05") or {}
                    prob = method.get("drawdown_prob_20") or {}
                    score_rows.append(
                        [
                            kind,
                            asset,
                            segment,
                            key,
                            block["n_origins"],
                            method.get("point_mae_pct"),
                            cov05.get("empirical"),
                            cov20.get("empirical"),
                            pb.get("mean"),
                            prob.get("mean_p"),
                            prob.get("base_rate"),
                            prob.get("brier"),
                            use_lows,
                        ]
                    )
    write_csv(
        PUBLIC / "controller-tail-risk-oos-weekly-scores.csv",
        [
            "outcome",
            "asset",
            "segment",
            "method",
            "n_origins",
            "point_mae_pct",
            "coverage_q05",
            "coverage_q20",
            "pinball_q05",
            "mean_p_drop_20",
            "base_rate_drop_20",
            "brier_drop_20",
            "uses_intraday_lows",
        ],
        score_rows,
    )

    horizon_rows = []
    for asset in ("BTC", "PENGU"):
        for horizon, block in data["evaluation"]["controller_horizons"][asset]["horizons"].items():
            for segment in ("development", "test"):
                row = block[segment]
                horizon_rows.append(
                    [
                        asset,
                        horizon,
                        segment,
                        row["n"],
                        row["ln_q05_coverage"],
                        row["fhs_q05_coverage"],
                        row["touch20_rate"],
                        row["ln_touch20_mean_p"],
                        row["ln_touch20_brier"],
                        row["fhs_touch20_mean_p"],
                        row["fhs_touch20_brier"],
                    ]
                )
    write_csv(
        PUBLIC / "controller-tail-risk-oos-controller-horizons.csv",
        [
            "asset",
            "horizon_days",
            "segment",
            "n",
            "fi_ln_1_q05_coverage",
            "fi_fhs_1_q05_coverage",
            "touch20_rate",
            "fi_ln_1_mean_touch_p",
            "fi_ln_1_touch_brier",
            "fi_fhs_1_mean_touch_p",
            "fi_fhs_1_touch_brier",
        ],
        horizon_rows,
    )


def write_emily_csv(data: dict) -> None:
    rows = []
    groups = (
        ("published_coinbase", "published", "coinbase"),
        ("published_bitstamp", "published", "bitstamp"),
        ("reconstruction_coinbase", "reconstruction", "coinbase"),
    )
    for key, sample, venue in groups:
        for target, node in data[key].items():
            for score_name, score in (node.get("scores") or {}).items():
                test = score.get("test") or {}
                alarms = score.get("test_alarms") or {}
                boot = (test.get("roc_auc_bootstrap") or {}).get("ci95") or [None, None]
                rows.append(
                    [
                        sample,
                        venue,
                        target,
                        score_name,
                        node.get("development_n"),
                        node.get("test_n"),
                        (node.get("test_event_rate") or {}).get("events"),
                        test.get("roc_auc"),
                        boot[0],
                        boot[1],
                        test.get("average_precision"),
                        test.get("brier"),
                        alarms.get("false_alarm_rate"),
                        alarms.get("hit_rate"),
                        alarms.get("n_alarms"),
                    ]
                )
            for bench_name, bench in (node.get("benchmarks") or {}).items():
                test = bench.get("test")
                if isinstance(test, dict):
                    auc = test.get("roc_auc")
                    ap = test.get("average_precision")
                    brier = test.get("brier")
                else:
                    # constant_base_rate stores the held-out Brier as test_brier.
                    auc = None
                    ap = None
                    brier = bench.get("test_brier")
                rows.append(
                    [
                        sample,
                        venue,
                        target,
                        bench_name,
                        node.get("development_n"),
                        node.get("test_n"),
                        (node.get("test_event_rate") or {}).get("events"),
                        auc,
                        None,
                        None,
                        ap,
                        brier,
                        None,
                        None,
                        None,
                    ]
                )
    write_csv(
        PUBLIC / "emily-vulnerability-index-eval-scores.csv",
        [
            "sample",
            "venue",
            "target",
            "score",
            "development_n",
            "test_n",
            "test_events",
            "roc_auc",
            "roc_auc_ci95_low",
            "roc_auc_ci95_high",
            "average_precision",
            "brier",
            "amber_false_alarm_rate",
            "hit_rate",
            "n_alarms",
        ],
        rows,
    )


def tail_page(data: dict) -> str:
    pengu = data["diagnosis"]["PENGU"]
    btc = data["diagnosis"]["BTC"]
    intra_btc = data["evaluation"]["weekly_low_intraday"]["BTC"]["segments"]["test"]
    intra_pengu = data["evaluation"]["weekly_low_intraday"]["PENGU"]["segments"]["test"]
    close_btc = data["evaluation"]["weekly_low_close"]["BTC"]["segments"]["test"]
    close_pengu = data["evaluation"]["weekly_low_close"]["PENGU"]["segments"]["test"]
    pengu_dev_n = data["evaluation"]["weekly_low_intraday"]["PENGU"]["segments"]["development"]["n_origins"]

    crash_rows = []
    for week in pengu["tail_weeks"]:
        crash_rows.append(
            [
                week["week_start"],
                f"{week['spot']:.6f}",
                f"{week['model_median']:.6f}",
                f"{week['actual_low']:.6f}",
                f"{week['drop_pct']:.1f}%",
                td(f"{week['signed_pct_error']:.1f}%", "miss"),
                td("yes", "miss"),
                f"{week['vol_ratio_window_to_90d']:.2f}",
            ]
        )

    btc_crash_rows = []
    for week in btc["tail_weeks"]:
        btc_crash_rows.append(
            [
                week["week_start"],
                f"{week['spot']:.2f}",
                f"{week['model_median']:.2f}",
                f"{week['actual_low']:.2f}",
                f"{week['drop_pct']:.1f}%",
                td(f"{week['signed_pct_error']:.1f}%", "miss"),
                td("yes", "miss"),
                f"{week['vol_ratio_window_to_90d']:.2f}",
            ]
        )

    def score_table(segment: dict, methods, include_tail: bool) -> str:
        headers = ["Method", "Point MAE", "5% quantile coverage"]
        if include_tail:
            headers += ["20% quantile coverage", "5% pinball", "Mean P(drop ≥ 20%)", "Brier"]
        else:
            headers += ["5% pinball"]
        rows = []
        for key, label in methods:
            method = segment["methods"][key]
            rows.append(method_row(label, method, include_tail=include_tail))
        return table(headers, rows)

    horizon_rows = []
    for asset in ("BTC", "PENGU"):
        for horizon in ("30", "90"):
            row = data["evaluation"]["controller_horizons"][asset]["horizons"][horizon]["test"]
            ln_cov = pct(row["ln_q05_coverage"])
            css = "miss" if row["ln_q05_coverage"] < 0.95 else ""
            horizon_rows.append(
                [
                    asset,
                    f"{horizon} days",
                    str(row["n"]),
                    td(ln_cov, css) if css else ln_cov,
                    pct(row["fhs_q05_coverage"]),
                    pct(row["touch20_rate"]),
                    pct(row["ln_touch20_mean_p"]),
                ]
            )

    body = f"""
        <header class="emily-hero">
          <div class="thesis-eyebrow">Controller · Tail-risk evaluation · <time datetime="2026-12-31">December 31, 2026</time></div>
          <h1>The weekly-low model missed every PENGU crash week.</h1>
          <p class="lede">A Coinbase reconstruction of the published 48-week calendar found 9/9 PENGU weeks with drops over 20%. The median forecast was too high in all nine weeks, and the 20th percentile was also breached in all nine.</p>
        </header>
        <div class="study">
          <aside><strong>PENGU crash-week misses: 9/9.</strong> Mean signed error {pengu['tail_mean_signed_pct_error']:.1f}%. Maximum signed error {pengu['tail_max_signed_pct_error']:.1f}%. The 20th-percentile level was breached in {pengu['tail_q20_breach_count']}/9 of those weeks. This evaluation did not change the live Controller, Forecast Intelligence issuance, Challenger controls, ledger records, or any published forecast.</aside>

          <h2>What was scored</h2>
          <p>Two different objects are easy to mix up. The live Forecast Intelligence Controller publishes 30-day and 90-day BTC and PENGU forecasts. The 48-week BTC/PENGU weekly-low audit is a retrospective reconstruction. This page reports the 31 December 2026 out-of-sample evaluation of those tail-risk misses. Protocol <code>{esc(data['protocol_id'])}</code> was frozen on {esc(data['protocol_frozen_on'])} before held-out test scores were computed.</p>
          <p>The published 48-week audit already reported that when PENGU fell more than 20% from the reference close, the volatility model's estimated low was too high in all nine such weeks. This evaluation reconstructs that rule on Coinbase OHLC, then scores the same model families and simple benchmarks on chronological out-of-sample windows.</p>
          <p class="caption">PENGU 2026 is chronological out-of-sample for these frozen rules. It is not a virgin sample relative to the published 48-week audit, which already examined those weeks.</p>

          <h2>Key results</h2>
          <h3>48-week Coinbase reconstruction</h3>
          <p class="caption">The reconstruction uses Coinbase OHLC, not the Equibles feed named on the published audit. Price levels will not match the published table exactly. The question is whether the same rule still misses large PENGU drawdowns.</p>
          {table(
              ["Reconstruction on Coinbase", "PENGU", "BTC"],
              [
                  ["Weeks scored", str(pengu["n_weeks"]), str(btc["n_weeks"])],
                  ["Weeks with >20% drop from Monday close", str(pengu["n_tail20"]), str(btc["n_tail20"])],
                  ["Median forecast too high in those weeks", td("9 / 9", "miss"), td("2 / 2", "miss")],
                  ["Mean signed error in those weeks", f"{pengu['tail_mean_signed_pct_error']:.1f}%", f"{btc['tail_mean_signed_pct_error']:.1f}%"],
                  ["Maximum signed error", f"{pengu['tail_max_signed_pct_error']:.1f}%", f"{btc['tail_max_signed_pct_error']:.1f}%"],
                  ["20th-percentile level also breached", td("9 / 9", "miss"), td("2 / 2", "miss")],
                  ["Mean absolute error in the other weeks", f"{pengu['nontail_mean_abs_pct_error']:.1f}%", f"{btc['nontail_mean_abs_pct_error']:.1f}%"],
              ],
          )}
          <p>The first reconstruction used zero log-return drift and reported 23.1% average and 32.6% maximum PENGU crash-week error. After correcting to the published zero-expected-price-growth rule, those figures are 22.4% and 31.9%. The 9/9 miss and the 9/9 breach of the 20th percentile did not change.</p>

          <h3>PENGU crash weeks on Coinbase</h3>
          {table(
              ["Week starts", "Monday close", "Model median", "Actual low", "Drop", "Signed error", "20% level breached", "Window vol / 90-day vol"],
              crash_rows,
              small=True,
          )}

          <h3>BTC crash weeks on Coinbase</h3>
          {table(
              ["Week starts", "Monday close", "Model median", "Actual low", "Drop", "Signed error", "20% level breached", "Window vol / 90-day vol"],
              btc_crash_rows,
              small=True,
          )}

          <h3>Held-out BTC intraday weekly lows</h3>
          <p class="caption">Test origins {esc(intra_btc['first_origin'])} to {esc(intra_btc['last_origin'])}. n = {intra_btc['n_origins']} overlapping Monday windows. About 8 of those weeks dropped more than 20% from the Monday close. The 20% drop base rate was 3.1%. Coverage is the share of weeks whose realized weekly low stayed at or above the predicted quantile. For a calibrated 5% quantile the nominal coverage is 95%. Intervals are moving-block bootstrap 95% intervals.</p>
          {score_table(intra_btc, TAIL_METHODS, True)}
          <p>On BTC intraday lows, the normal models' 5% weekly-low quantile covered about 90% to 91% of weeks, below the 95% nominal rate. Historical simulation over 365 days was closer to nominal coverage and had the lowest 5% pinball loss. The pinball intervals overlap, so this is not a sharp ranking. The clearer miss is probability: FI-LN-1 assigned a mean 0.6% chance to a 20% weekly-low drop, against a 3.1% realized rate. Historical simulation assigned 3.0%.</p>
          <p>FI-FHS-1 is estimated on closes. After restoring the live mirrored pool, its 20% weekly-low quantile covered 71.5% of BTC test weeks against intraday lows, up from 64.6% in the unmirrored reconstruction. That is still below the 80% nominal rate. Part of the remaining gap is the close-versus-low mismatch.</p>

          <h3>Held-out BTC close weekly minima</h3>
          <p class="caption">n = {close_btc['n_origins']}. Five weeks had a close-to-close weekly minimum more than 20% below the Monday close.</p>
          {score_table(close_btc, CLOSE_METHODS, False)}
          <p>On closes, BTC 5% weekly-low coverage is near nominal for the lognormal model. The live Controller's close definition is easier than the audit's traded-low definition. That does not repair the 30-day close-range result below.</p>

          <h3>Held-out PENGU intraday weekly lows</h3>
          <p class="caption">Test origins {esc(intra_pengu['first_origin'])} to {esc(intra_pengu['last_origin'])}. n = {intra_pengu['n_origins']} overlapping Monday windows. Seven weeks dropped more than 20% from the Monday close. The 20% drop base rate was 13.7%. Development n = {pengu_dev_n}, which is too small for a stable tail ranking.</p>
          {score_table(intra_pengu, TAIL_METHODS, True)}
          <p>PENGU test intervals are wide. Historical simulation covered the 5% and 20% weekly-low quantiles more often than FI-LN-1. It also over-predicted 20% drops (mean probability 19.7% versus a 13.7% base rate) and did not win on Brier score. The audit GBM median remained about 23% too high in the seven test weeks with >20% drops. Fifty-one overlapping weeks cannot support a model switch.</p>
          <p>PENGU close weekly minima, same test origins: FI-LN-1 5% coverage was {pct(close_pengu['methods']['fi_ln_blend']['coverage']['0.05']['empirical'])}. Close-based PENGU weekly lows were less hostile to the lognormal model than traded lows.</p>

          <h3>Live Controller 30-day and 90-day close ranges</h3>
          <p class="caption">Coverage is the share of origins whose horizon-end close stayed at or above the 5% quantile. Path minima are used only for the 20% touch columns. The first version of this evaluation compared terminal-close 5% quantiles with path minima and reported BTC 30-day FI-LN-1 coverage of 87.2%. That comparison was invalid. After scoring the horizon-end close, BTC 30-day FI-LN-1 5% coverage is 91.1%.</p>
          {table(
              ["Asset", "Horizon", "n", "FI-LN-1 5% coverage", "FI-FHS-1 5% coverage", "Realized 20% close-touch rate", "FI-LN-1 mean touch probability"],
              horizon_rows,
          )}
          <p>FI-LN-1 30-day lower-tail coverage is still below 95% for both assets. FI-FHS-1 is closer to nominal or wider. PENGU 90-day samples are small, and overlapping 90-day windows are strongly dependent.</p>

          <h2>Methodology</h2>
          <p>Declared in <code>scripts/tail_risk_eval/protocol.py</code> before test scoring.</p>
          {table(
              ["Item", "Rule"],
              [
                  ["Data", "Free public daily OHLC. Primary venue Coinbase (BTC-USD, PENGU-USD). Backup fixtures: OKX and Bitstamp. Incomplete 31 December 2026 UTC day excluded. Last complete day: 30 December 2026."],
                  ["Origin", "Each Monday UTC close. Forecast uses only bars dated on or before that Monday."],
                  ["Weekly window", "Next 7 UTC days. Primary outcome: minimum daily low. Secondary outcome: minimum daily close, matching the live Controller's close definition."],
                  ["BTC split", "Development origins 2016-01-01 through 2021-12-31. Test origins 2022-01-01 through 2026-12-30. A development window that would finish after 2021-12-31 is purged."],
                  ["PENGU split", "Coinbase PENGU-USD starts 2025-02-13. First Monday with 90 prior bars is 2025-05-19. Development through 2025-12-31. Test 2026-01-01 through 2026-12-30."],
                  ["Metrics", "Weekly-low coverage at quantiles 0.05, 0.10, 0.20, 0.50; pinball loss on log weekly lows; exceedance rates for 10/20/30% drops; Brier score and mean probability for a 20% weekly-low drop."],
                  ["Uncertainty", "Wilson 95% intervals for rates. Moving-block bootstrap, block = 8 weekly origins, 1,000 draws, seed 20261231. Weekly windows overlap, so the origin count is not an independent sample size."],
                  ["Untuned live parameters", "FI blend weights, EWMA λ, FHS window minima, and the audit's 90-day window were copied from published rules. They were not re-fit on the test period."],
              ],
              wrap=True,
          )}
          <p>A data-quality screen was added after development diagnostics found one Coinbase BTC-USD bad tick: 2017-04-15 low 0.06 against a Bitstamp low of 1165. A bar is unusable if its low is below 5% of the session body. That screen is not a model parameter. BTC development origin counts exclude the contaminated week.</p>
          <p>The published weekly-low audit uses geometric Brownian motion with zero expected price growth, so the log drift is -σ²/2. Live FI-LN-1 remains zero log-return drift, matching the live forecast code. Those are different published rules.</p>

          <h2>What the evidence supports</h2>
          <ul>
            <li>The 9/9 PENGU miss is real on a second public venue. It is produced by scoring a median weekly-low forecast, from a normal model, against crash-week traded lows.</li>
            <li>The same normal model's 20th percentile also failed in those crash weeks. The miss is not only a point-forecast labelling problem.</li>
            <li>BTC crash weeks show volatility lag and near-zero normal-model tail probabilities. PENGU crash weeks more often look like jumps that a 90-day normal window does not price.</li>
            <li>Live FI-LN-1 30-day terminal-close 5% coverage is below 95% on the held-out weekly origins (BTC 91.1%, PENGU 87.5%). The earlier path-minimum comparison overstated that gap.</li>
            <li>Live FI-FHS-1 is wider on terminal-close ranges. Its mirrored weekly-low quantiles are still too shallow when scored against traded weekly lows.</li>
            <li>The live ledger still cannot calibrate these probabilities. Four correlated PENGU resolutions are not a tail sample.</li>
          </ul>

          <h2>What the evidence does not support</h2>
          <ul>
            <li>It does not support replacing the live ensemble with historical simulation, Student-t, or a worst-drop rule.</li>
            <li>It does not support a claim that any method here is calibrated. Overlapping windows, one venue, and a short PENGU history all cut the effective sample.</li>
            <li>It does not rehabilitate the 48-week audit as a live track record. The audit remains a retrospective reconstruction whose comparison rules were chosen after seeing history.</li>
            <li>It does not show that PENGU tail risk is fully described by BTC beta or by Emily's vulnerability index. Those are separate objects.</li>
          </ul>

          <h2>Limitations</h2>
          <ul>
            <li>Coinbase OHLC is not the Equibles feed named on the published audit.</li>
            <li>Coinbase PENGU history starts 2025-02-13. OKX PENGU-USDT starts 2024-12-17 and was stored as a backup fixture, not used for scoring.</li>
            <li>One Coinbase BTC bad tick was screened after it was found. The screen is disclosed above.</li>
            <li>Weekly origins overlap. Block bootstrap reduces, and does not remove, that dependence.</li>
            <li>Student-t weekly minima were simulated on closes. Normal weekly minima used the continuous-minimum formula. Those two constructions are not identical.</li>
            <li>GARCH(1,1) was not separately estimated. EWMA with λ = 0.94 is the RiskMetrics special case already used by FI-FHS-1.</li>
            <li>No paid data, no Equibles re-download, and no live ledger writes.</li>
          </ul>
          <p>Until a pre-registered forward test exists, the honest public statement is the current one: the weekly-low audit missed the crash weeks, the live sample is too small, and the lognormal tail is too thin for traded-low crash risk. This page does not change live issuance.</p>

          <h2>Sources and downloads</h2>
          <p>Full write-up: <a href="{GH}/blob/main/docs/audits/controller-tail-risk-oos.md">docs/audits/controller-tail-risk-oos.md</a>. Evaluation scripts: <a href="{GH}/tree/main/scripts/tail_risk_eval">scripts/tail_risk_eval</a>. Reproduce with fixtures only: <code>PYTHONPATH=scripts python3 -m tail_risk_eval</code>.</p>
          <ul>
            <li><a href="/controller-tail-risk-oos-results.json">controller-tail-risk-oos-results.json</a> · <a href="{GH}/blob/main/docs/audits/controller-tail-risk-oos-results.json">GitHub copy</a></li>
            <li><a href="/controller-tail-risk-oos-crash-weeks.csv">controller-tail-risk-oos-crash-weeks.csv</a></li>
            <li><a href="/controller-tail-risk-oos-weekly-scores.csv">controller-tail-risk-oos-weekly-scores.csv</a></li>
            <li><a href="/controller-tail-risk-oos-controller-horizons.csv">controller-tail-risk-oos-controller-horizons.csv</a></li>
            <li><a href="/btc-pengu-forecast-audit">48-week BTC and PENGU forecast audit</a></li>
            <li><a href="/emily-vulnerability-index-eval">Emily vulnerability index evaluation</a></li>
          </ul>
          <footer class="caption">Evaluation date 31 December 2026. Scope: evaluation only. Live Controller rules, Forecast Intelligence issuance, Challenger controls, ledger records, public/catalog.json, and newsletter issues were not changed. No forecasts were appended.</footer>
        </div>
    """
    return page_shell(
        slug="controller-tail-risk-oos",
        title="Controller tail-risk out-of-sample evaluation",
        description="Out-of-sample evaluation of Controller and weekly-low tail-risk misses. PENGU crash-week reconstruction missed 9/9 weeks with drops over 20%.",
        og_description="PENGU crash-week misses: 9/9. Held-out tail coverage and live Controller close-range scores.",
        nav='<a href="/forecast-intelligence#fi-ledger">← Forecast Intelligence</a> <a href="/btc-pengu-forecast-audit">48-week audit</a> <a href="/emily-vulnerability-index-eval">Emily evaluation</a>',
        body=body,
    )


def emily_score_row(label: str, score_or_bench: dict, alarms: bool = False) -> list[str]:
    test = score_or_bench.get("test") or score_or_bench
    auc = test.get("roc_auc")
    ap = test.get("average_precision")
    note = ""
    boot = (test.get("roc_auc_bootstrap") or {}).get("ci95")
    perm = (test.get("permutation") or {}).get("p_ge")
    bits = []
    if boot and boot[0] is not None:
        bits.append(f"bootstrap {num(boot[0])} to {num(boot[1])}")
    if perm is not None:
        bits.append(f"permutation p = {num(perm, 3)}")
    if alarms and score_or_bench.get("test_alarms"):
        a = score_or_bench["test_alarms"]
        bits.append(f"amber false-alarm rate {pct(a.get('false_alarm_rate'), 0)}")
    note = ". ".join(bits)
    css = "miss" if auc is not None and auc < 0.5 else ""
    auc_cell = td(num(auc), css) if css else num(auc)
    return [label, auc_cell, num(ap), note or ""]


def emily_page(data: dict) -> str:
    cov = data["coverage"]
    pub7 = data["published_coinbase"]["btc_dd_7d_20"]
    vuln = pub7["scores"]["vulnerability"]
    recon7 = data["reconstruction_coinbase"]["btc_dd_7d_20"]
    recon30 = data["reconstruction_coinbase"]["btc_dd_30d_20"]
    pub30 = data["published_coinbase"]["btc_dd_30d_20"]
    pub_hy = data["published_coinbase"]["hy_widen_30d"]

    pub_rows = [
        emily_score_row("Published vulnerability", vuln, alarms=True),
        emily_score_row("Published active panic", pub7["scores"]["active"]),
        emily_score_row("Forced-deleveraging risk", pub7["scores"]["forced_deleveraging_risk"]),
        emily_score_row("Equity-rates divergence", pub7["scores"]["equity_rates_divergence"]),
        emily_score_row("Trailing 30-day realized vol", pub7["benchmarks"]["trail_vol_30d"]),
        emily_score_row("Trailing 30-day drawdown", pub7["benchmarks"]["trail_dd_30d"]),
        emily_score_row("HY OAS level", pub7["benchmarks"]["hy_level"]),
        emily_score_row("HY OAS 5-observation change", pub7["benchmarks"]["hy_change_5obs"]),
    ]
    recon7_rows = [
        emily_score_row("Partial vulnerability", recon7["scores"]["vulnerability"], alarms=True),
        emily_score_row("Partial active panic", recon7["scores"]["active"]),
        emily_score_row("Trailing 30-day drawdown", recon7["benchmarks"]["trail_dd_30d"]),
        emily_score_row("Trailing 30-day realized vol", recon7["benchmarks"]["trail_vol_30d"]),
        emily_score_row("HY OAS level", recon7["benchmarks"]["hy_level"]),
        emily_score_row("HY OAS 5-observation change", recon7["benchmarks"]["hy_change_5obs"]),
    ]
    recon30_rows = []
    for label, block in (
        ("Partial vulnerability", recon30["scores"]["vulnerability"]),
        ("Partial active panic", recon30["scores"]["active"]),
        ("Equity-rates divergence", recon30["scores"]["equity_rates_divergence"]),
        ("Trailing 30-day realized vol", recon30["benchmarks"]["trail_vol_30d"]),
        ("Trailing 30-day drawdown", recon30["benchmarks"]["trail_dd_30d"]),
        ("HY OAS level", recon30["benchmarks"]["hy_level"]),
        ("HY OAS 5-observation change", recon30["benchmarks"]["hy_change_5obs"]),
    ):
        test = block.get("test") or {}
        recon30_rows.append(
            [
                label,
                num(test.get("roc_auc")),
                num(test.get("average_precision")),
                num(test.get("brier"), 3),
            ]
        )
    recon30_rows.append(
        ["Development base rate", "n/a", "n/a", num(recon30["benchmarks"]["constant_base_rate"]["test_brier"], 3)]
    )

    body = f"""
        <header class="emily-hero">
          <div class="thesis-eyebrow">Emily · Vulnerability index evaluation · <time datetime="2026-12-31">December 31, 2026</time></div>
          <h1>The published vulnerability index has no outcome and no horizon.</h1>
          <p class="lede">On the held-out published 7-day 20% drawdown test, vulnerability ROC-AUC was 0.31. Amber alarms had an 89% false-alarm rate. The live page already states that the meter is not a crash probability.</p>
        </header>
        <div class="study">
          <aside><strong>Held-out published 7-day AUC 0.31. Amber false-alarm rate 89%.</strong> The index has no published outcome or horizon. Evaluation targets on this page were defined by the protocol because the index does not name one. They are not Emily's stated intent. Published Emily scores, forecasts, Panic Meter values, and the Q1 2027 timeline were not changed.</aside>

          <h2>What the index claims to measure</h2>
          <p>{esc(data['claimed_measure'])}</p>
          <p>{esc(data['claimed_not'])}</p>
          <p><strong>{esc(data['horizon_statement'])}</strong></p>
          <p>CPI is not an input. ETF flows are listed as explicit gaps and are not scored. Protocol <code>{esc(data['protocol_id'])}</code> was frozen on {esc(data['protocol_frozen_on'])} before held-out test scores were computed.</p>
          <p>Published history in this evaluation runs from {esc(cov['first'][:10])} to {esc(cov['last'][:10])}, {cov['published_rows']} UTC dates, with {esc(', '.join(cov['missing_utc_dates']))} missing. Vulnerability stayed between <strong>{cov['vulnerability_min']} and {cov['vulnerability_max']}</strong>. Active panic ranged from {cov['active_min']} to {cov['active_max']}.</p>

          <h2>Live vulnerability weights</h2>
          <p class="caption">Copied from the live updater. Not re-estimated.</p>
          {table(
              ["Component", "Weight", "Main inputs"],
              [
                  ["Leverage and crowding", "23", "OKX funding and 7-day open-interest change; CoinMarketCap funding, basis, and open interest / market cap"],
                  ["Momentum and sentiment", "14", "Alternative.me Fear & Greed; absolute BTC 7-day change"],
                  ["Crypto concentration", "13", "Alt breadth versus BTC; BTC dominance"],
                  ["Cross-market transmission", "22", "VIX, HY OAS, 10-year yield, WTI, broad dollar"],
                  ["Liquidity and absorption", "10", "DefiLlama stablecoin 7-day change; crypto volume / market cap"],
                  ["Consumer exhaustion", "10", "Real spending versus income, saving rate, Michigan sentiment"],
                  ["Equity-rates divergence", "8", "Nasdaq versus 10-year, growth leadership, VIX/HY calm"],
              ],
              wrap=True,
          )}

          <h2>Key results: published scores</h2>
          <h3>Held-out 7-day BTC drawdown of at least 20%</h3>
          <p>Development origins with a complete purged 7-day window: {pub7['development_n']}. Event count: <strong>0</strong>. A logistic map could not be fit.</p>
          <p>Test origins: {pub7['test_n']}. Events: <strong>7 / 47 = 14.9%</strong> (Wilson 95% 7.4% to 27.7%). The seven event days are 2026-11-27 through 2026-12-03. On those days published vulnerability was 43 to 48.</p>
          {table(["Score or benchmark", "Test ROC-AUC", "Average precision", "Notes"], pub_rows)}
          <p>Amber alarms (vulnerability ≥ 45) covered {vuln['test_alarms']['n_alarms']} of {pub7['test_n']} test days. False-alarm rate: <strong>89%</strong>. Hit rate: {vuln['test_alarms']['n_hits']} / {vuln['test_alarms']['n_events']} = 57% (Wilson 25% to 84%). In the high development tercile, the test event rate was <strong>0 / 14</strong>. The yellow bucket had a higher event rate than the amber bucket. That pattern weakens a ranking interpretation of the published score on this window.</p>
          <p>Bitstamp labels produced the same 7-day test AUC, 0.31. The realized-vol spike test used the same seven dates as the 7-day 20% drawdown test, so those two published results are not independent.</p>

          <h3>Held-out 30-day drawdowns</h3>
          <p>The purge rule left <strong>one</strong> published development origin for 30-day targets. Every one of the {pub30['test_n']} test origins had a 30-day low at least 20% below the origin close, and at least 30% as well. ROC-AUC is undefined when a sample has only events. This is a design failure of the short published history under the frozen split, not a skill result.</p>
          <p>Descriptive full published sample, not the frozen test: 46 of 55 complete 30-day windows were 20% drawdowns. Vulnerability AUC was 0.45. Active-panic AUC was 0.81. Active panic is defined to rise after damage appears, so that higher AUC is consistent with a contemporaneous stress reading. It is not evidence that vulnerability forecasts the crash.</p>

          <h3>HY widening on the published sample</h3>
          <p>Test n = {pub_hy['test_n']}, events = {pub_hy['test_event_rate']['events']}. Vulnerability AUC {num(pub_hy['scores']['vulnerability']['test']['roc_auc'])}. Equity-rates divergence AUC {num(pub_hy['scores']['equity_rates_divergence']['test']['roc_auc'])} and forced-deleveraging AUC {num(pub_hy['scores']['forced_deleveraging_risk']['test']['roc_auc'])} on this tiny sample. Bootstrap intervals were unavailable or wide. These HY results are too small to support a transmission claim.</p>

          <h2>Key results: partial reconstruction</h2>
          <p>A full historical reconstruction of the live index is not available from point-in-time public series in this repository. A partial reconstruction applies the published thresholds to BTC closes, lagged FRED prints, Fear & Greed, and DefiLlama stablecoins. Leverage and concentration stay missing. Usable vulnerability weight is 64, above the live 60% floor. These scores cannot validate the live Panic Meter.</p>
          <p>On the overlapping published dates, partial reconstructed vulnerability differed from the published score by 4.1 points on average and 12 points at most. The reconstruction is a related reading. It is not the published index.</p>

          <h3>Test 7-day BTC drawdown ≥ 20%</h3>
          <p>Test n = {recon7['test_n']}, events = {recon7['test_event_rate']['events']} ({pct(recon7['test_event_rate']['rate'])}).</p>
          {table(["Score or benchmark", "Test ROC-AUC", "Average precision", "Notes"], recon7_rows)}
          <p>Partial vulnerability ranks these rare 7-day drops better than chance in this reconstruction. Trailing drawdown ranks them at least as well (AUC {num(recon7['benchmarks']['trail_dd_30d']['test']['roc_auc'])} vs {num(recon7['scores']['vulnerability']['test']['roc_auc'])}). Brier scores sit on the base rate. Amber alarms fire on {recon7['scores']['vulnerability']['test_alarms']['n_alarms']} days, with a {pct(recon7['scores']['vulnerability']['test_alarms']['false_alarm_rate'], 0)} false-alarm rate.</p>

          <h3>Test 30-day BTC drawdown ≥ 20%</h3>
          <p>Development n = {recon30['development_n']}, event rate {pct(recon30['development_event_rate']['rate'])}. Test n = {recon30['test_n']}, event rate {pct(recon30['test_event_rate']['rate'])}.</p>
          {table(["Score or benchmark", "Test ROC-AUC", "Average precision", "Brier"], recon30_rows)}
          <p>After matching the live 45-day consumer window, test 30-day 20% AUC is 0.65 (bootstrap 0.47 to 0.79). Test Brier 0.234 vs base-rate 0.208. The logistic map fit on development data has a worse test Brier score than the constant base rate. High-tercile test event rate is 33%, versus 16% in the low tercile, but the mid tercile is 13%. The ranking is uneven.</p>
          <p>For 30-day drawdowns of at least 30%, partial vulnerability AUC is {num(data['reconstruction_coinbase']['btc_dd_30d_30']['scores']['vulnerability']['test']['roc_auc'])} and HY OAS level AUC is {num(data['reconstruction_coinbase']['btc_dd_30d_30']['benchmarks']['hy_level']['test']['roc_auc'])}.</p>
          <p>Realized-vol spikes: partial vulnerability AUC {num(data['reconstruction_coinbase']['rv_spike_7d']['scores']['vulnerability']['test']['roc_auc'])}; trailing drawdown {num(data['reconstruction_coinbase']['rv_spike_7d']['benchmarks']['trail_dd_30d']['test']['roc_auc'])}. HY widening of 50 bp in 30 days: partial vulnerability AUC {num(data['reconstruction_coinbase']['hy_widen_30d']['scores']['vulnerability']['test']['roc_auc'])}; HY level AUC {num(data['reconstruction_coinbase']['hy_widen_30d']['benchmarks']['hy_level']['test']['roc_auc'])}. A score that already contains HY can rank later HY changes. That is not independent confirmation of crash forecasting.</p>

          <h2>Methodology</h2>
          <p>Declared in <code>scripts/emily_vuln_eval/protocol.py</code> before test scoring. Published scores were used as stored. They were not altered.</p>
          {table(
              ["Item", "Rule"],
              [
                  ["Outcome prices", "Coinbase BTC-USD daily OHLC, reused from the tail-risk fixtures. Bitstamp is the backup. Last complete UTC day: 2026-12-30."],
                  ["Drawdown", "Minimum subsequent daily low versus the origin close. Targets: 7-day ≥20%, 30-day ≥20%, 30-day ≥30%."],
                  ["Realized-vol spike", "Forward 7-day close-to-close realized vol ≥ 1.75× trailing 30-day vol and ≥ 70% annualized."],
                  ["HY widening", "BAMLH0A0HYM2 up at least 0.50 percentage points over the next 30 days."],
                  ["Published split", "Development origins through 2026-11-05. Test origins from 2026-11-06. A development window that finishes after 2026-11-05 is purged."],
                  ["Reconstruction split", "Development 2024-02-15 through 2025-06-30. Test 2025-07-01 through 2026-12-30. Same purge rule."],
                  ["Alarm", "Published Amber floor, score ≥ 45. Not fit on outcomes."],
                  ["Probability map", "Univariate logistic fit on development origins only."],
                  ["Uncertainty", "Wilson 95% intervals. Moving-block bootstrap, block = 14 days, 1,000 draws, seed 20261231. Daily 7-day and 30-day windows overlap, so origin counts are not independent sample sizes."],
              ],
              wrap=True,
          )}
          <p>Not reconstructable here without inventing values: CoinPaprika breadth, dominance, market cap, and volume-to-cap; OKX and CoinMarketCap funding, open interest, and liquidations; ETF flows; CPI. FRED daily prints are lagged one day. Monthly consumer series use the live updater's 45-day FRED window. HY OAS on FRED currently starts 2023-12-31, so the reconstruction starts 2024-02-15. FRED and DefiLlama files are current vintages, not ALFRED real-time vintages. That is a remaining look-ahead risk.</p>

          <h2>Supported and unsupported conclusions</h2>
          <p>Supported as descriptions of this sample, not as live-skill claims:</p>
          <ul>
            <li>The published vulnerability meter has no stated horizon and is not a probability.</li>
            <li>During the published window, vulnerability stayed in a 14-point band while BTC later printed a large decline.</li>
            <li>On the held-out published 7-day 20% test, vulnerability did not rank event days above non-event days. Simple HY level ranked them slightly better, still near chance.</li>
            <li>A partial reconstruction of the non-leverage, non-concentration slice ranks some later BTC stress better than chance. Trailing drawdown matches or beats that ranking on 7-day events. Calibration is not shown.</li>
          </ul>
          <p>Not supported:</p>
          <ul>
            <li>That the live index is a crash probability or a 7-day / 30-day forecast.</li>
            <li>That published vulnerability led the November-December 2026 drawdown cluster.</li>
            <li>That the reconstruction validates the live weights, including leverage and concentration.</li>
            <li>That any Brier improvement over the base rate has been shown for the published score. The published development samples had zero 7-day events, so the probability map was not fit.</li>
            <li>That CPI or ETF flows drive the live meter. They are not inputs.</li>
          </ul>

          <h2>Limitations</h2>
          <ul>
            <li>Published history is 85 days and covers one late-2026 decline. Overlapping windows reduce the independent event count to a handful of clusters.</li>
            <li>The frozen 30-day published split is unusable: one development origin, and a 100% test event rate.</li>
            <li>Full point-in-time reconstruction of the live formula is blocked by missing breadth, dominance, leverage, and liquidation history.</li>
            <li>FRED HY OAS coverage is short. Current-vintage FRED and DefiLlama files can revise.</li>
            <li>Drawdown labels use Coinbase lows. Venue differences can move a threshold event.</li>
            <li>Alarm, bucket, and lead-time statistics on the published test set rest on seven clustered 7-day events.</li>
            <li>No hindsight retuning was done. The unusable 30-day published split was left as frozen.</li>
          </ul>
          <p>Keep publishing the meter as a structural reading, and keep the page language that it is not a crash probability. Do not retune weights or bands on this retrospective sample. This page does not change the live index.</p>

          <h2>Sources and downloads</h2>
          <p>Full write-up: <a href="{GH}/blob/main/docs/audits/emily-vulnerability-index-eval.md">docs/audits/emily-vulnerability-index-eval.md</a>. Evaluation scripts: <a href="{GH}/tree/main/scripts/emily_vuln_eval">scripts/emily_vuln_eval</a>. Reproduce with fixtures only: <code>PYTHONPATH=scripts python3 -m emily_vuln_eval</code>.</p>
          <ul>
            <li><a href="/emily-vulnerability-index-eval-results.json">emily-vulnerability-index-eval-results.json</a> · <a href="{GH}/blob/main/docs/audits/emily-vulnerability-index-eval-results.json">GitHub copy</a></li>
            <li><a href="/emily-vulnerability-index-eval-scores.csv">emily-vulnerability-index-eval-scores.csv</a></li>
            <li><a href="/emily">Emily daily snapshot</a></li>
            <li><a href="/controller-tail-risk-oos">Controller tail-risk evaluation</a></li>
          </ul>
          <footer class="caption">Evaluation date 31 December 2026. Scope: evaluation only. Emily's published forecasts, Panic Meter, risk scores, Q1 2027 timeline, live models, historical forecasts, ledgers, and public/catalog.json were not changed. Nothing in the live score was rewritten for this page.</footer>
        </div>
    """
    return page_shell(
        slug="emily-vulnerability-index-eval",
        title="Emily vulnerability index evaluation",
        description="Historical stress evaluation of Emily's vulnerability index. The index has no published outcome or horizon. Held-out 7-day AUC 0.31; amber false-alarm rate 89%.",
        og_description="No published outcome or horizon. Held-out 7-day AUC 0.31. Amber false-alarm rate 89%.",
        nav='<a href="/emily">← Emily</a> <a href="/forecast-intelligence">Forecast Intelligence</a> <a href="/controller-tail-risk-oos">Controller evaluation</a>',
        body=body,
    )


def main() -> int:
    tail = load(TAIL_JSON)
    emily = load(EMILY_JSON)
    copy_json(TAIL_JSON, "controller-tail-risk-oos-results.json")
    copy_json(EMILY_JSON, "emily-vulnerability-index-eval-results.json")
    write_tail_csvs(tail)
    write_emily_csv(emily)
    tail_html = PUBLIC / "controller-tail-risk-oos.html"
    emily_html = PUBLIC / "emily-vulnerability-index-eval.html"
    tail_html.write_text(tail_page(tail), encoding="utf-8")
    emily_html.write_text(emily_page(emily), encoding="utf-8")
    print(f"wrote {tail_html.relative_to(ROOT)}")
    print(f"wrote {emily_html.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
