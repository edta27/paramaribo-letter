# Controller tail-risk forecast: chronological out-of-sample evaluation

Evaluation date: 31 December 2026.  
Protocol: `controller-tail-risk-oos-2026-12-31`, frozen the same day before held-out test scores were computed.  
Scope: evaluation only. Live Controller rules, Forecast Intelligence issuance, Challenger controls, ledger records, `public/catalog.json`, and newsletter issues were not changed. No forecasts were appended.

Machine-readable results: [controller-tail-risk-oos-results.json](controller-tail-risk-oos-results.json).  
Reproduce with fixtures only: `PYTHONPATH=scripts python3 -m tail_risk_eval`. Tests do not use the network.

## What this note is about

Two different objects are easy to mix up.

1. The live Forecast Intelligence Controller publishes 30-day and 90-day BTC and PENGU forecasts from FI-LN-1 (driftless lognormal, blended 30/90/365-day realized volatility) and FI-FHS-1 (EWMA-filtered historical simulation, mirrored). Events are defined on daily UTC closes. As of 31 December 2026 the live ledger has 112 issued forecasts and 4 resolved, all correlated PENGU upside triggers. That live sample cannot judge tail calibration.
2. The 48-week BTC/PENGU weekly-low audit is a retrospective reconstruction. Its volatility model uses 90 days of log-return volatility, geometric Brownian motion with zero expected price growth, a continuous weekly minimum, and the **median** of that minimum as the point forecast. The published page reports that when PENGU fell more than 20% from the reference close, the model low was too high in all nine such weeks (22.4% average error, 31.4% maximum).

This evaluation diagnoses those weekly-low misses, then scores the same model families and simple benchmarks on chronological out-of-sample windows.

## Pre-registered design

Declared in `scripts/tail_risk_eval/protocol.py` before test scoring.

| Item | Rule |
|---|---|
| Data | Free public daily OHLC. Primary venue Coinbase (`BTC-USD`, `PENGU-USD`). Backup fixtures: OKX and Bitstamp. Incomplete 31 December 2026 UTC day excluded. Last complete day: 30 December 2026. |
| Fixtures | `scripts/tail_risk_eval/fixtures/2026-12-31/`, retrieved 2026-12-31T11:55:50Z. Fetch script: `scripts/tail_risk_eval/fetch_ohlc.py`. |
| Origin | Each Monday UTC close. Forecast uses only bars dated on or before that Monday. |
| Weekly window | Next 7 UTC days. Primary outcome: minimum daily **low**. Secondary outcome: minimum daily **close**, matching the live Controller's close definition. |
| BTC split | Development origins 2016-01-01 through 2021-12-31. Test origins 2022-01-01 through 2026-12-30. Same holdout start as the existing FI walk-forward. A development window that would finish after 2021-12-31 is purged. |
| PENGU split | Coinbase PENGU-USD starts 2025-02-13. First Monday with 90 prior bars is 2025-05-19. Development through 2025-12-31. Test 2026-01-01 through 2026-12-30. |
| Metrics | Weekly-low coverage at quantiles 0.05, 0.10, 0.20, 0.50 (nominal coverage 1-q); pinball loss on log weekly lows; exceedance rates for 10/20/30% drops from the origin close; Brier score and mean probability for a 20% weekly-low drop. |
| Uncertainty | Wilson 95% intervals for rates. Moving-block bootstrap, block = 8 weekly origins, 1,000 draws, seed 20261231. Weekly windows overlap, so the origin count is not an independent sample size. |
| Benchmarks | Historical-simulation quantiles over trailing 90/180/365 days; EWMA volatility (`λ = 0.94`) with a normal continuous minimum; Student-t with pre-declared `df = 5` and 2,000 Monte Carlo paths; naive last 4-week and 12-week worst drop. |
| Untuned live parameters | FI blend weights, EWMA `λ`, FHS window minima, and the audit's 90-day window were copied from published rules. They were not re-fit on the test period. |

PENGU 2026 is chronological out-of-sample for these frozen rules. It is **not** a virgin sample relative to the published 48-week audit, which already examined those weeks.

A data-quality screen was added after development diagnostics found one Coinbase BTC-USD bad tick: 2017-04-15 low `0.06` against a Bitstamp low of `1165`. A bar is unusable if its low is below 5% of the session body. That screen is not a model parameter. The 10 October 2025 PENGU wick remains usable. BTC development origin counts below exclude the contaminated week.

## Review corrections after the first scores

Vercel Agent Review on PR #47 identified three reconstruction errors. The frozen splits and benchmark parameters were not changed. The evaluation was rerun after these formula corrections.

1. The published weekly-low audit uses geometric Brownian motion with **zero expected price growth**, so the log drift is `-σ²/2`. The first reconstruction used zero log-return drift. That raised the reconstructed lows and the crash-week errors. Coinbase prices now recover the published 2026-01-07 PENGU 20% level `0.010110` to five decimals. Live FI-LN-1 remains zero log-return drift, matching `forecast.py`.
2. The first 30/90-day coverage calculation compared terminal-close 5% quantiles with path minima and treated 95% as the nominal rate. Live FI quantiles are horizon-end close quantiles. Coverage now uses the terminal close. Touch probabilities still use path minima.
3. The first weekly FI-FHS-1 reconstruction pooled only original path minima. Live FI-FHS-1 mirrors every path. Weekly-low quantiles and 20% drop probabilities now use the original-plus-mirrored pool.

Changed headline numbers and the conclusions that moved are listed in the sections below.

## Diagnosis: what produced the tail misses

The 48-week rule was reconstructed on Coinbase OHLC with the published calendar (Monday close, Tuesday gap, Wednesday-Tuesday lows, 8-day continuous minimum, zero expected price growth). Equibles prices from the published page are not reused. The question is whether the same rule still misses large drawdowns.

| Reconstruction on Coinbase | PENGU | BTC |
|---|---|---|
| Weeks scored | 48 | 48 |
| Weeks with >20% drop from Monday close | 9 | 2 |
| Median forecast too high in those weeks | 9 / 9 | 2 / 2 |
| Mean signed error in those weeks | 22.4% | 32.9% |
| Maximum signed error | 31.9% | 40.1% |
| 20th-percentile level also breached | 9 / 9 | 2 / 2 |
| Mean absolute error in the other weeks | 5.2% | 3.8% |

The first reconstruction, which used zero log-return drift, reported 23.1% average and 32.6% maximum PENGU crash-week error. After the drift correction those figures are 22.4% and 31.9%. The published Equibles figures were 22.4% average and 31.4% maximum. The 9/9 miss and the 9/9 breach of the 20th percentile did not change.

### Hypotheses

**Median point forecast is not a tail forecast. Supported.**  
The published point forecast is the median of the weekly-low distribution. In a week that drops more than 20%, the realized low is in the left tail, so the median is expected to sit above the realized low. Scoring that median against crash lows will look like a systematic miss even if the median is doing what a median does.

**Normal / GBM tails are too thin for the crash weeks. Supported.**  
If the only problem were the median, the model's own 20th percentile would still cover most of those weeks. On the Coinbase reconstruction the 20th percentile was breached in all nine PENGU crash weeks and both BTC crash weeks. The published 20% level was not a reliable floor.

**90-day volatility lag. Supported for BTC crash weeks, not as the main PENGU explanation.**  
In the two BTC crash weeks, realized window volatility was about 3.4 times the trailing 90-day estimate, and the normal model assigned essentially zero probability to a 20% weekly drop. In the nine PENGU crash weeks, window volatility averaged only 1.09 times the 90-day estimate. Several PENGU crash weeks had **lower** window volatility than the trailing estimate. Those misses look more like jumps or gap risk than a slow volatility lag.

**Clipping or floors. Not supported.**  
The audit formula has no weekly-low floor. Live FI-LN-1 and FI-FHS-1 do not clip weekly lows. Live touch probabilities are monotonically adjusted after estimation; that step is not part of the 48-week audit.

**PENGU limited history. Supported as a constraint, not as a complete cause.**  
Coinbase PENGU-USD starts 2025-02-13. Live FI PENGU filtered-historical-simulation history starts 2026-01-10. A 90-day window on a young meme coin contains few independent crash observations. Short history makes tail quantiles noisy. It does not by itself explain why a normal model places the 20th percentile above every crash low.

**Lookahead in rule selection. Supported as a research-design defect.**  
The audit page states that the price source and comparison rules were chosen after seeing market history. Each weekly estimate still used only earlier prices. That is reconstruction lookahead, not bar-level lookahead inside a week.

**Intraday low versus close. Supported as a definition mismatch.**  
The 48-week audit scores daily lows. Live Controller events use daily UTC closes. Intraday lows are deeper than closes, so a close-based range understates traded lows.

**Live lognormal ranges too narrow. Supported on the existing FI holdout. Weaker, but still present, on this weekly-origin reconstruction after the coverage fix.**  
The published FI backtest already records FI-LN-1 90% close ranges covering 82% of holdout outcomes. The first version of this note compared the live 30-day FI-LN-1 terminal-close 5% quantile with path minima and reported 87.2% coverage. That comparison was invalid. After scoring the horizon-end close, BTC 30-day FI-LN-1 5% coverage is 91.1% (Wilson 95% interval 86.9% to 94.0%, n = 257 overlapping windows) against a 95% nominal rate. The lower tail is still a bit narrow. The earlier 87.2% figure overstated the gap.

## Held-out weekly-low results

Coverage below is the share of weeks whose realized weekly low stayed at or above the predicted quantile. For a calibrated 5% quantile the nominal coverage is 95%. Pinball loss is on log weekly lows; smaller is better. Intervals are moving-block bootstrap 95% intervals unless noted.

### BTC, intraday weekly lows, test origins 2022-01-03 to 2026-12-21

n = 260 overlapping Monday windows. About 8 of those weeks dropped more than 20% from the Monday close. The 20% drop base rate was 3.1%.

| Method | Point MAE | 5% quantile coverage | 20% quantile coverage | 5% pinball | Mean P(drop ≥ 20%) | Brier |
|---|---|---|---|---|---|---|
| Audit 90-day GBM median / quantiles | 4.07% [3.33, 4.71] | 90.8% [86.9, 94.6] | 80.4% | 0.0107 [0.0072, 0.0134] | 0.5% | 0.0304 |
| FI-LN-1 blended vol | 4.03% [3.27, 4.67] | 90.8% [87.3, 94.6] | 80.0% | 0.0107 [0.0073, 0.0134] | 0.6% | 0.0302 |
| FI-FHS-1 close-path minima | 4.44% [3.51, 5.28] | 91.5% [88.1, 95.4] | 71.5% | 0.0108 [0.0074, 0.0132] | 2.0% | 0.0298 |
| FI ensemble | 4.07% [3.23, 4.81] | 91.2% [87.7, 95.0] | 77.7% | 0.0107 [0.0073, 0.0132] | 1.3% | 0.0299 |
| Historical simulation, 365 days | 4.08% [3.31, 4.76] | 92.7% [89.2, 95.4] | 80.4% | 0.0095 [0.0073, 0.0113] | 3.0% | 0.0296 |
| EWMA normal | 4.06% [3.26, 4.72] | 90.0% [86.9, 94.2] | 80.4% | 0.0112 [0.0075, 0.0140] | 0.7% | 0.0300 |
| Student-t, df = 5 | 4.22% [3.33, 5.01] | 87.7% [83.8, 92.3] | 75.4% | 0.0115 [0.0076, 0.0145] | 0.5% | 0.0303 |
| Naive last 12-week worst drop | 11.90% [9.79, 13.63] | n/a | n/a | n/a | n/a | n/a |

On BTC intraday lows, the normal models' 5% weekly-low quantile covered about 90% to 91% of weeks, below the 95% nominal rate. Historical simulation over 365 days was closer to nominal coverage and had the lowest 5% pinball loss. The pinball intervals overlap, so this is not a sharp ranking. The clearer miss is probability: FI-LN-1 assigned a mean 0.6% chance to a 20% weekly-low drop, against a 3.1% realized rate. Historical simulation assigned 3.0%.

FI-FHS-1 is estimated on closes. After restoring the live mirrored pool, its 20% weekly-low quantile covered 71.5% of BTC test weeks against intraday lows, up from 64.6% in the unmirrored reconstruction. That is still below the 80% nominal rate. Part of the remaining gap is the close-versus-low mismatch.

The naive worst-drop rule is a poor median forecast and a less-bad crash floor: in the eight BTC test weeks with >20% drops, its mean signed error was 7.2%, against about 27% for the GBM median.

### BTC, close weekly minima, same test origins

n = 260. Five weeks had a close-to-close weekly minimum more than 20% below the Monday close.

| Method | Point MAE | 5% quantile coverage | 5% pinball |
|---|---|---|---|
| FI-LN-1 | 4.26% [3.64, 4.74] | 94.6% [91.9, 97.3] | 0.0090 |
| FI-FHS-1 | 3.82% [3.18, 4.36] | 94.2% [91.5, 97.3] | 0.0095 |
| FI ensemble | 3.90% [3.27, 4.39] | 94.6% [91.9, 97.3] | 0.0092 |
| Historical simulation, 365 days | 3.89% [3.23, 4.43] | 93.5% [90.4, 96.2] | 0.0087 |
| Student-t, df = 5 | 3.84% [3.19, 4.36] | 93.1% [90.4, 96.2] | 0.0091 |

On closes, BTC 5% weekly-low coverage is near nominal for the lognormal model. The live Controller's close definition is easier than the audit's traded-low definition. That does not repair the 30-day close-range result above.

### PENGU, intraday weekly lows, test origins 2026-01-05 to 2026-12-21

n = 51 overlapping Monday windows. Seven weeks dropped more than 20% from the Monday close. The 20% drop base rate was 13.7%. Development n = 32, which is too small for a stable tail ranking.

| Method | Point MAE | 5% quantile coverage | 20% quantile coverage | 5% pinball | Mean P(drop ≥ 20%) | Brier |
|---|---|---|---|---|---|---|
| Audit 90-day GBM | 7.62% [5.49, 9.23] | 92.2% [86.3, 98.0] | 76.5% | 0.0123 [0.0082, 0.0151] | 11.4% | 0.1202 |
| FI-LN-1 blended vol | 7.77% [5.46, 9.41] | 90.2% [82.4, 98.0] | 72.5% | 0.0131 [0.0086, 0.0169] | 11.0% | 0.1210 |
| FI-FHS-1 | 8.89% [5.79, 10.91] | 90.2% [82.4, 98.0] | 64.7% | 0.0131 [0.0080, 0.0173] | 7.1% | 0.1242 |
| FI ensemble | 8.04% [5.20, 9.87] | 90.2% [82.4, 98.0] | 66.7% | 0.0131 [0.0082, 0.0170] | 9.1% | 0.1220 |
| Historical simulation, 365 days | 7.78% [6.11, 9.16] | 94.1% [88.2, 100] | 82.4% | 0.0139 [0.0121, 0.0152] | 19.7% | 0.1262 |
| EWMA normal | 7.67% [5.16, 9.36] | 90.2% [82.4, 98.0] | 70.6% | 0.0137 [0.0079, 0.0179] | 9.5% | 0.1251 |
| Student-t, df = 5 | 8.74% [5.64, 10.78] | 88.2% [80.4, 96.1] | 66.7% | 0.0147 [0.0080, 0.0199] | 7.1% | 0.1234 |
| Naive last 12-week worst drop | 16.75% [13.05, 20.92] | n/a | n/a | n/a | n/a | n/a |

PENGU test intervals are wide. Historical simulation covered the 5% and 20% weekly-low quantiles more often than FI-LN-1. It also **over**-predicted 20% drops (mean probability 19.7% versus a 13.7% base rate) and did not win on Brier score. The audit GBM median remained about 23% too high in the seven test weeks with >20% drops. The naive 12-week worst-drop rule again had worse MAE and a smaller crash-week error (4.4%).

### PENGU, close weekly minima, test

n = 51. FI-LN-1 5% coverage was 96.1% [90.2, 100]. Close-based PENGU weekly lows were less hostile to the lognormal model than traded lows. Five close-based weeks still dropped more than 20%.

### Live Controller 30-day and 90-day close ranges, test origins

These scores use the published FI-LN-1 and FI-FHS-1 terminal-close quantiles. Coverage is the share of origins whose horizon-end close stayed at or above the 5% quantile. Path minima are used only for the 20% touch columns.

| Asset | Horizon | n | FI-LN-1 5% coverage | FI-FHS-1 5% coverage | Realized 20% close-touch rate | FI-LN-1 mean touch probability |
|---|---|---|---|---|---|---|
| BTC | 30 days | 257 | 91.1% | 95.7% | 12.5% | 10.1% |
| BTC | 90 days | 248 | 94.0% | 99.6% | 31.5% | 32.6% |
| PENGU | 30 days | 48 | 87.5% | 95.8% | 47.9% | 37.3% |
| PENGU | 90 days | 39 | 92.3% | 94.9% | 48.7% | 60.7% |

The first version of this table used path minima and reported BTC 30-day FI-LN-1 coverage of 87.2% and FI-FHS-1 coverage of 91.1%. Those figures were too low for a terminal-close quantile. After the correction, FI-LN-1 30-day lower-tail coverage is still below 95% for both assets. FI-FHS-1 is closer to nominal or wider. PENGU 90-day samples are small, and overlapping 90-day windows are strongly dependent. Touch rates and Brier scores did not change, because those already used path minima.

## How the current methods compare with the benchmarks

On held-out BTC intraday weekly lows, 365-day historical simulation was the most convincing simple benchmark for tail **coverage** and for the frequency of 20% drops. Its pinball advantage over FI-LN-1 is small and the intervals overlap. EWMA-normal scaling did not beat the 90-day or blended-vol normal models. The pre-declared Student-t Monte Carlo, run on discrete closes, did not improve 5% coverage. That comparison is imperfect: the normal models use a continuous minimum, while the Student-t draws use daily closes.

On held-out PENGU intraday weekly lows, historical simulation again covered the stated quantiles more often. It did not dominate Brier scores. Fifty-one overlapping weeks cannot support a model switch.

The naive last-N-week worst-drop rule is not a calibrated quantile. It is useful only as a reminder that a crash-floor heuristic can sit closer to realized crash lows while being a worse typical-week forecast.

None of these comparisons is a reason to change the live Controller in this pull request.

## What the evidence supports

- The 9/9 PENGU miss is real on a second public venue. It is produced by scoring a **median weekly-low** forecast, from a **normal** model, against **crash-week traded lows**.
- The same normal model's 20th percentile also failed in those crash weeks. The miss is not only a point-forecast labelling problem.
- BTC crash weeks show volatility lag and near-zero normal-model tail probabilities. PENGU crash weeks more often look like jumps that a 90-day normal window does not price.
- Live FI-LN-1 30-day terminal-close 5% coverage is below 95% on the held-out weekly origins (BTC 91.1%, PENGU 87.5%). The earlier path-minimum comparison overstated that gap.
- Live FI-FHS-1 is wider on terminal-close ranges. Its mirrored weekly-low quantiles are still too shallow when scored against traded weekly lows.
- The live ledger still cannot calibrate these probabilities. Four correlated PENGU resolutions are not a tail sample.

## What the evidence does not support

- It does not support replacing the live ensemble with historical simulation, Student-t, or a worst-drop rule.
- It does not support a claim that any method here is calibrated. Overlapping windows, one venue, and a short PENGU history all cut the effective sample.
- It does not rehabilitate the 48-week audit as a live track record. The audit remains a retrospective reconstruction whose comparison rules were chosen after seeing history.
- It does not show that PENGU tail risk is fully described by BTC beta or by Emily's vulnerability index. Those are separate objects.

## Limitations

- Coinbase OHLC is not the Equibles feed named on the published audit.
- Coinbase PENGU history starts 2025-02-13. OKX PENGU-USDT starts 2024-12-17 and was stored as a backup fixture, not used for scoring.
- One Coinbase BTC bad tick was screened after it was found. The screen is disclosed above.
- Weekly origins overlap. Block bootstrap reduces, and does not remove, that dependence.
- Student-t weekly minima were simulated on closes. Normal weekly minima used the continuous-minimum formula. Those two constructions are not identical.
- The audit reconstruction uses zero expected price growth. Live FI-LN-1 and the EWMA-normal benchmark use zero log-return drift, matching the live FI code. Those are different published rules, not interchangeable labels.
- GARCH(1,1) was not separately estimated. EWMA with `λ = 0.94` is the RiskMetrics special case already used by FI-FHS-1.
- No paid data, no Equibles re-download, and no live ledger writes.

## Proposal only: pre-registered forward test

Do not change live issuance on the strength of this note. If the owner wants a candidate change, the narrowest forward test is:

1. Keep FI-LN-1, FI-FHS-1, and the ensemble unchanged.
2. Shadow-score, without publishing as the official forecast, a 365-day historical-simulation 5% and 20% weekly-low quantile and a 20% weekly-low drop probability, using only data available at each Monday origin.
3. Score traded lows and closes separately.
4. Freeze the rule before the first forward week. Review only after at least 26 non-overlapping weeks, and do not retune on those weeks.
5. Require the shadow rule to beat FI-LN-1 on 5% pinball loss **and** on 20% drop Brier score, with block-bootstrap intervals that exclude zero, before any issuance change is proposed.

Until that forward test exists, the honest public statement is the current one: the weekly-low audit missed the crash weeks, the live sample is too small, and the lognormal tail is too thin for traded-low crash risk.

## Reproduction

```bash
# Fixtures are committed. Tests do not fetch.
python3 -m unittest discover -s scripts/forecast_intelligence/tests -t scripts -p 'test_tail_risk_eval.py'

# Optional: refresh fixtures from public endpoints. Not used by tests.
PYTHONPATH=scripts python3 -m tail_risk_eval.fetch_ohlc

# Recompute the frozen evaluation.
PYTHONPATH=scripts python3 -m tail_risk_eval
```
