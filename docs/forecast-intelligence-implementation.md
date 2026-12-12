# Forecast Intelligence: implementation plan and audit

Branch: `controller/forecast-intelligence` · Spec: `docs/forecast-intelligence-framework.md` · Model version: `fi-1.0.0`

This document records what the repository already does, what the Forecast Intelligence (FI) system adds, how the work is phased, and which parts are fully functional, prototypes, or blocked on data that has no free source.

## 1. Audit of the existing system

| Component | Where | What it does today | How FI uses it |
|---|---|---|---|
| Emily daily snapshot | `scripts/update_emily.py` → `public/emily-live.js` | Pulls CoinPaprika, Alternative.me, OKX, CoinMarketCap (key optional), DefiLlama, FRED (VIX, DGS10, HY OAS, WTI, broad dollar, S&P 500, Nasdaq, PCE/income/saving/sentiment). Computes rotation, panic-vulnerability and active-panic meters. Fail-closed: required BTC data must be fresh. | Read-only input. FI never recomputes Emily's meters; it shows them as the primary panic meters and cross-references them. |
| Emily history | `public/emily-history.json` | One row per snapshot day (66 rows since 2026-10-06). | Trend context, corroboration of BTC price. |
| Research ledger | `public/emily-research-ledger.js` | Competing models, source-confidence ladder, registered hypotheses, Controller governance rules. | Hypotheses are shown as hypotheses, never as evidence. Governance rules are enforced in code (frozen definitions, no moving deadlines, visible opponent model). |
| Panic and vulnerability meters | `update_emily.py::vulnerability_and_active` | Weighted component scores with a 60% coverage floor. | Reused as-is. FI adds liquidity/credit sub-scores that are labelled as indices, not probabilities. |
| Wildcard gates | `emily.js` | Five-state evidence gate, separate from the meter. | Unchanged. |
| Council forecast ledger | `research/forecast-ledger.csv` | 26 dated council forecasts (IR-2026-08-19A … IR-2026-11-20A). Prose event definitions; `actual_outcome` is blank for every row. | Imported read-only as legacy records. Not rewritten, not auto-scored (their events are prose; scoring needs `prompts/review-forecast.md`). |
| Research CSVs | `research/*.csv` | Event-window OHLC, cross-asset moves, Farside ETF flows. | Farside files feed the ETF-flow indicator with their real dates (manual, so freshness is graded). |
| Chart atlas | `scripts/build_chart_atlas.py` → `public/charts/atlas.json` | Coin Metrics community data (PriceUSD, MVRV), OKX OI, Deribit options. | FI fetches the same Coin Metrics series for full daily history; atlas is untouched. |
| Automation | `.github/workflows/*.yml` | Emily at 14:37 and 20:23 UTC, equity desk, site rebuild, subscriber notify. | New workflow runs after Emily. Existing workflows unchanged. |
| API endpoints | `api/*.js` (subscribe, unsubscribe, notify) | Resend email. | Untouched. FI adds no server code and no secrets. |
| Vercel | `vercel.json` (static, `public/` output, `.vercelignore` excludes `research/`) | Static hosting with clean URLs. | New page `/forecast-intelligence` is static. Research data stays out of the deploy; a public ledger export is written to `public/`. |

Gaps found during the audit:

- No IMF, BIS, World Bank or ESRB research exists in the repository. Only the WEF Global Risks Report 2026 is integrated. FI shows the institutional register honestly: WEF is the only reviewed entry; the others are listed as not yet reviewed.
- No machine-checkable forecast record exists. The legacy ledger cannot produce a Brier score without manual resolution.
- No full BTC daily history is stored in the repo; the atlas fetches it each run but does not keep it.
- The sandbox used to write this code cannot reach market-data hosts. All fetchers are tested against recorded response formats; live data arrives through the GitHub Actions run.

## 2. Architecture

```
Emily snapshot + history + research ledger      FRED · Coin Metrics · CoinGecko · OKX · Solana RPC
                 \                                 /
                  scripts/forecast_intelligence/sources.py  (fail-closed fetch → research/forecast-intelligence/data/)
                                   |
                        evidence.py   Evidence Verification Engine
                                   |
          history.py (cycles, technicals, correlations, crises)   liquidity.py (liquidity & credit)
                                   |
                         regime.py   Market Regime Detection (BTC, equities, credit)
                                   |
                       forecast.py   Price engine + timing engine (two model families)
                                   |
                  crypto_stress.py   Valuation + conditional stress matrix (BTC, PENGU; registry-driven)
                                   |
         controller.py  draft  ──frozen packet──>  challenger.py (independent module and model)
                                   |  <── findings
                    controller.py  dispositions + final assessment (fail-closed on bad data)
                                   |
                         ledger.py   append-only hash-chained ledger (issue / revision / resolution)
                                   |
                        scoring.py   Brier, price and timing error, calibration, walk-forward backtest
                                   |
              public/forecast-intelligence.json  →  /forecast-intelligence page
```

All engines are standard-library Python (the Actions runner installs nothing). The page is static HTML plus vanilla JS that reads the generated JSON.

## 3. Phases and dependencies

| Phase | Work | Depends on |
|---|---|---|
| 1 | Common utilities, source registry, fetchers with caches and manifest | — |
| 2 | Evidence verification (credibility, freshness, corroboration, correlation, fact/interpretation, traceability) | 1 |
| 3 | BTC history analysis, liquidity and credit engine | 1, 2 |
| 4 | Regime detection with mixed/uncertain states and vulnerability vs active crisis | 2, 3 |
| 5 | Price and timing engines (lognormal + filtered historical simulation), scenarios | 3 |
| 6 | Crypto valuation and stress testing (BTC, PENGU), prior hypotheses register | 3, 5 |
| 7 | Challenger and Controller synthesis | 2–6 |
| 8 | Ledger, resolution, scoring, walk-forward backtest | 5, 7 |
| 9 | Page, Emily link, stress calculator, calibration charts | all |
| 10 | Tests (Python `unittest`, Node `node:test`), workflow, preview, PR | all |

## 4. Rules enforced in code

- A missing value stays missing. No fetcher substitutes a default, and scores report their coverage; below 50% coverage a score is withheld.
- Vulnerability and liquidity/credit scores are 0–100 indices with `kind: "index_not_probability"`.
- Every probability carries `probability_kind` (model-implied, uncalibrated) and every conditional probability names its condition.
- The ledger is append-only and hash-chained; a test fails if an existing line changes. Revisions create a new forecast ID and the original stays scored.
- Forecasts are issued on a fixed weekly cadence regardless of conditions, so the record cannot be curated.
- Resolution uses only data dated after issuance and inside the window. Gaps delay resolution instead of resolving to "no".
- Calibration is not claimed until at least 50 resolved forecasts from at least 20 independent weekly batches exist.
- The Controller cannot issue forecasts when the reference price fails verification, and must record a disposition for every Challenger finding before issuing.
- Non-`main` branches run in preview mode: forecasts are computed and displayed but not written to the permanent ledger.
- No trading, no keys in the repository, no production change without merge approval.

## 5. Data availability

| Indicator | Source | Status |
|---|---|---|
| BTC daily price, MVRV | Coin Metrics community API | Live (daily) |
| Fed balance sheet (WALCL), TGA (WTREGEN), ON RRP | FRED | Live (weekly / daily) |
| SOFR, IORB, 2y/10y/30y Treasury | FRED | Live (daily) |
| HY and CCC OAS | FRED (ICE BofA) | Live (daily) |
| USD/JPY | FRED (H.10) | Delayed by release schedule |
| Japan 10y government bond yield | FRED (OECD, monthly) | Delayed by construction |
| US M2 | FRED (monthly) | Live; used only as a partial proxy |
| Global M2 | none free and FX-consistent | Unavailable |
| MOVE index | ICE, proprietary | Unavailable |
| Bank CDS | paid vendors only | Unavailable |
| Private credit defaults | no timely free series | Unavailable |
| VIX, S&P 500, Nasdaq | FRED | Live |
| Stablecoin supply, funding, OI, liquidations | Emily snapshot (DefiLlama, OKX, CoinMarketCap) | Live via Emily |
| BTC ETF flows | Farside, manual research CSVs | Manual; graded for freshness |
| Order-book depth | OKX public order book | Single-venue proxy |
| Liquidation heatmaps | CoinGlass and similar, paid | Unavailable (aggregate liquidations used instead) |
| Long/short-term holder supply | Glassnode, paid | Unavailable (MVRV proxy only) |
| PENGU price, supply, volume, ATH, comparables | CoinGecko public API | Live |
| PENGU largest token accounts | Solana JSON-RPC `getTokenLargestAccounts` | Live; accounts are not holders |
| PENGU exchange reserves | Arkham/Nansen, paid | Unavailable |
| PENGU ecosystem revenue | not verifiable from free sources | Unavailable |

## 6. Status at delivery (11 December 2026)

| Module | Status |
|---|---|
| A. Evidence verification | Functional. Live run: data quality A, no conflicts, BTC price corroborated across Coin Metrics, CoinPaprika, CoinGecko and OKX. |
| B. Regime detection | Functional on live data for BTC, equities and credit. Thresholds are v1 judgment settings, not calibrated. |
| C. Liquidity and credit | Functional for 16 FRED series plus Emily inputs. Global M2, MOVE, bank CDS and private credit are unavailable by design (no free source). |
| D. Price and timing | Functional for BTC and PENGU. Probabilities are model-implied and uncalibrated. |
| E. Challenger | Functional; import isolation and "never simply agree" are enforced by tests. |
| F. Crypto valuation and stress | Functional. PENGU holder concentration is unavailable: both public Solana RPC endpoints refuse GitHub Actions (429/403). Exchange reserves and ecosystem revenue are unavailable. |
| G. Ledger and learning | Ledger, resolution and scoring are functional and tested; nothing is recorded until the first run on `main`. The walk-forward backtest runs on the full Coin Metrics history. |
| Page | `/forecast-intelligence`, linked from Emily. |

Tests: 103 Python (`python3 -m unittest discover -s scripts/forecast_intelligence/tests -t scripts`) and 7 Node (`node --test scripts/forecast_intelligence/tests_js/*.test.js`), all passing locally and in Actions.

## 7. Running it

```bash
python3 scripts/build_forecast_intelligence.py            # fetch + preview (no ledger writes)
python3 scripts/build_forecast_intelligence.py --offline  # cached data only
python3 scripts/build_forecast_intelligence.py --publish  # main only: record forecasts and resolutions
```

The **Forecast Intelligence** workflow runs at 15:13 and 20:53 UTC on `main` (after Emily) and on every push to this branch that touches the engines. Before merging, remove the `push:` trigger for this branch from `.github/workflows/forecast-intelligence.yml` or leave it; it is inert once the branch is gone.
