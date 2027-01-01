# The Paramaribo Letter

The Paramaribo Letter is an independent research newsletter on Bitcoin, crypto, and macro liquidity. It publishes dated desk notes, chart packs, and machine-readable forecast records. The work is educational scenario research. It is not personalized advice, a solicitation, or a promise of performance.

Canonical site: [https://www.paramariboletter.com](https://www.paramariboletter.com)

Production `*.vercel.app` hosts 308-redirect to that canonical domain. This repository is the source for the static site in `public/`.

## License

Source code in this repository is licensed under the MIT License. See [LICENSE](LICENSE). Copyright 2026 The Paramaribo Letter.

Newsletter issues, research data, ledgers, reports, documentation, and other published content are licensed under Creative Commons Attribution 4.0 International (CC BY 4.0). See [LICENSE-CONTENT](LICENSE-CONTENT) for the legal-code links, the covered paths, and the attribution rules.

Preferred citation:

- Issue: `The Paramaribo Letter. "{issue title}." {YYYY-MM-DD}. https://www.paramariboletter.com/issue?id={issue-id}`
- Dataset or ledger export: `The Paramaribo Letter. {dataset or file name}. Retrieved {YYYY-MM-DD}. {canonical URL}`

Name CC BY 4.0, link to https://creativecommons.org/licenses/by/4.0/, and say if you changed the material. Third-party market data and quoted sources remain under their original terms.

## What the publication contains

- Newsletter issues in `public/issues/` and prerendered HTML in `public/issue-pages/`.
- Chart desk packs in `public/charts/packs/` and a long-horizon atlas in `public/charts/atlas.json`.
- Emily, a daily market snapshot (`public/emily-live.js`, `public/emily-history.json`).
- Forecast Intelligence: evidence checks, regimes, liquidity and credit, BTC and PENGU forecasts, an independent Challenger, and a permanent ledger.
- A separate prospective editorial forecast ledger, plus a legacy register of quoted historical issue forecasts.
- An equity desk at `/desk` with watchlist quotes and filing indexes.

Issue bylines in the catalog are `The Paramaribo Letter`. The public research pages do not currently name a human author or editor.

## How research and forecasting work

Forecast Intelligence and the newsletter are related, and they are not the same record.

1. Emily refreshes a daily snapshot from public market sources.
2. Forecast Intelligence reads that snapshot plus cached series (Coin Metrics, CoinGecko, FRED, OKX, and other public sources listed in the FI snapshot). Missing values stay missing.
3. Evidence is classified. Observations, derived values, interpretations, and hypotheses are stored separately. Hypotheses are not counted as evidence.
4. Regime, liquidity, price, and timing engines produce model-implied, uncalibrated probabilities and ranges.
5. The Challenger reviews the draft. The Controller must record a disposition for each finding. If the BTC reference price fails verification, new FI forecasts are withheld.
6. Issued FI forecasts are appended to a SHA-256 hash-chained ledger. Resolutions are later append-only records. Nothing in that chain is edited in place.

Newsletter issues also publish scenario weights and close-based conditions. Those historical editorial forecasts were not written into the FI ledger. A separate editorial ledger now exists for prospective quantitative editorial forecasts recorded before or at publication. Historical issues are not backfilled. See [docs/editorial-forecast-ledger.md](docs/editorial-forecast-ledger.md).

### Labels used in the published work

The site does not stamp every sentence with one global enum. The labels that do appear are:

- Issue prose often marks **Observed**, **Calculated**, and **Inference**, and uses **MISSING / NOT VERIFIED** when a needed series is absent.
- Forecast Intelligence stores executive statements as `kind: fact` or `kind: interpretation`, and evidence rows with classifications such as `verified observation`, `single-source observation`, `conflicting observation`, `stale observation`, `derived from observations`, `hypothesis (not evidence)`, and `missing`.
- Research standards require observation, interpretation, and scenario to stay distinct. Agreement among agents that share the same inputs is not treated as independent confirmation.

### Live track record

These counts were computed from the committed ledgers on 31 December 2026. Recompute them with the commands below; do not treat this paragraph as a permanent scoreboard.

Forecast Intelligence ledger (`public/forecast-ledger.json`):

- 116 hash-chained records
- 112 issued forecasts (56 BTC, 56 PENGU)
- 4 resolved forecasts, all PENGU `daily_close_at_or_above` contracts that shared the 30 December 2026 trigger close
- 0 resolved BTC forecasts
- 108 issued forecasts still open

That is a small live sample. Four correlated PENGU resolutions are not four independent market events. Calibration is not claimed. The implementation notes say calibration is withheld until at least 50 resolved forecasts from at least 20 independent weekly batches exist.

Editorial ledger (`public/editorial-forecast-ledger.json`):

- 1 record, a ledger-opening note
- 0 issued editorial forecasts
- 0 resolutions

Legacy editorial register (`public/editorial-forecast-legacy-register.json`):

- 40 issues scanned
- 34 issues with extracted quantitative or scenario quotes
- extracted items are marked unscorable; no outcomes or scores are assigned

The [48-week BTC/PENGU audit](https://www.paramariboletter.com/btc-pengu-forecast-audit) is a retrospective reconstruction of weekly-low rules. It is not the live Forecast Intelligence ledger. The audit page reports that when PENGU fell more than 20% from the reference close, the volatility model's estimated low was too high in all nine such weeks.

The [Controller tail-risk evaluation](https://www.paramariboletter.com/controller-tail-risk-oos) reconstructs that weekly-low rule on Coinbase and scores held-out windows. The Coinbase reconstruction missed 9/9 PENGU crash weeks. The [Emily vulnerability index evaluation](https://www.paramariboletter.com/emily-vulnerability-index-eval) reports that the index has no published outcome or horizon, a held-out 7-day AUC of 0.31, and an 89% amber false-alarm rate.

On the 31 December 2026 01:22:35 UTC Forecast Intelligence snapshot, the Controller withheld new forecasts because the BTC reference price did not verify (`CH-01`).

## Repository layout

| Path | Role |
|---|---|
| `public/` | Vercel output directory and static site |
| `public/catalog.json` | Issue index used by the homepage, RSS, sitemap, and `llms.txt` |
| `public/issues/` | Issue metadata and HTML bodies |
| `research/forecast-intelligence/ledger.jsonl` | Canonical FI hash chain. Not deployed (`.vercelignore` excludes `/research`) |
| `public/forecast-ledger.json` | Public FI ledger export |
| `research/editorial-forecast-ledger/` | Canonical editorial chain and legacy register |
| `scripts/forecast_intelligence/` | FI engines, ledger, Challenger, Controller |
| `scripts/editorial_forecast_ledger/` | Editorial ledger tools |
| `scripts/build_feeds.py` | Sitemap, RSS, `llms.txt`, and the Forecast Intelligence no-JS summary. Reads `catalog.json`. Never writes it |
| `scripts/publish_letter.py` | Append-only issue publisher and site rebuild |
| `docs/` | Implementation notes, audits, and research-data documentation |
| `middleware.js` | Rewrites `/issue?id=` to prerendered HTML; host redirects live in `vercel.json` |

## Run tests

From the repository root:

```bash
python3 -m unittest discover -s scripts/forecast_intelligence/tests -t scripts
PYTHONPATH=scripts python3 -m unittest discover -s scripts/editorial_forecast_ledger/tests -t scripts
python3 -m unittest discover -s scripts/seo_tests -p 'test_*.py'
PYTHONPATH=scripts python3 -m unittest discover -s scripts/emily_vuln_eval/tests -t scripts
node --test scripts/forecast_intelligence/tests_js/*.test.js
node --test scripts/seo_tests/*.test.mjs
python3 scripts/audit_research_site.py --scope all
python3 scripts/verify_public_ledgers.py
```

These tests are local. They do not need network access.

## Verify ledger hash chains locally

Each ledger line is `{seq, type, recorded_at, payload, prev_hash, hash}`. `hash` is SHA-256 of the canonical JSON object `{seq, type, recorded_at, payload, prev_hash}` with sorted keys and no extra whitespace. The genesis `prev_hash` is 64 zeros. The same rule is used by `scripts/forecast_intelligence/ledger.py` and `scripts/editorial_forecast_ledger/ledger.py`.

```bash
python3 scripts/verify_public_ledgers.py
```

```bash
PYTHONPATH=scripts python3 -c "from forecast_intelligence.ledger import load; from forecast_intelligence.common import LEDGER_PATH; recs = load(LEDGER_PATH); print(len(recs), recs[-1]['hash'] if recs else None)"
```

```bash
PYTHONPATH=scripts python3 -m editorial_forecast_ledger verify
```

The first command checks both canonical JSONL files and both public JSON exports, then prints issued and resolved counts. The second command uses the official FI loader. The third command verifies the editorial chain and its schema rules.

## Data sources and limitations

Forecast Intelligence uses public sources named in `public/forecast-intelligence.json` (`manifest` and evidence rows). Typical inputs include Coin Metrics community BTC series, CoinGecko, FRED macro and credit series, OKX public market data, and Emily's snapshot. Some desired series have no free source in this repository, including global M2, MOVE, bank CDS, private-credit defaults, paid liquidation heatmaps, and Glassnode holder series. Those gaps stay missing.

Known limitations:

- Market data can be delayed, revised, incomplete, or inconsistent across venues.
- FI probabilities are model-implied and uncalibrated on the current resolved sample.
- Emily vulnerability and active-panic readings are indices, not crash probabilities.
- The editorial live ledger has not yet recorded a forecast.
- Historical issue scenarios often lack a fixed evaluation timestamp and are not scored.
- The BTC/PENGU 48-week audit chose its comparison rules after seeing history.
- Public JSON files are static exports, not a versioned research API. An authoritative schema has not been established. That remains an open item; see [docs/research-data.md](docs/research-data.md).

## Publication workflow

High-level path from draft to live site:

1. Issue source files are added under `public/issues/`. The publisher never deletes an older issue. Future issues should also add `public/issues/{id}.forecasts.json` with structured editorial forecasts and a UTC `freeze_at`.
2. `python3 scripts/publish_letter.py --dry-run` plans the editorial ledger writes and does not change the catalog, issue files, or ledger.
3. `python3 scripts/publish_letter.py --rebuild` records prospective editorial forecasts at the issue freeze timestamp, then rebuilds `catalog.json`, `catalog.js`, prerendered issue pages, topic hubs, `sitemap.xml`, `feed.xml`, `llms.txt`, and the Forecast Intelligence static summary. Do not hand-edit those generated files. Historical issues are not backfilled. Forecasts that lack a measurable event or fixed horizon are flagged and stored as unscorable. Invalid or duplicate ledger entries abort the publish.
4. After a horizon ends, resolve due editorial forecasts from a recorded price file with `PYTHONPATH=scripts python3 -m editorial_forecast_ledger resolve --prices path/to/closes.json --write`. That path uses the existing Brier and log scores and regenerates `public/editorial-forecast-ledger.json`.
5. A push to `main` deploys `public/` on Vercel.
6. If `public/catalog.json` on `main` changes and the featured issue id is new, the **Notify letter subscribers** GitHub Action emails subscribers. Merging a catalog change can therefore send mail. Do not run `scripts/publish_letter.py --notify` unless that send is intended.
7. If issue files land on `main` without the publisher step, **Rebuild generated site pages** regenerates the site files, records any new issue's editorial forecasts, and does not send subscriber email.
8. Forecast Intelligence refreshes on a schedule after Emily. On `main` it may append FI ledger records. It does not write `public/catalog.json`.

Research data documentation: [docs/research-data.md](docs/research-data.md) and the public page [https://www.paramariboletter.com/research-data](https://www.paramariboletter.com/research-data).

Site deploy notes: [public/README.md](public/README.md).
