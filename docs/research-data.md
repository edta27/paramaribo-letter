# Public research data

This note documents the machine-readable files the site already publishes. It describes current structures. It does not define a new production research API.

Canonical host: `https://www.paramariboletter.com`

Human-readable page: [https://www.paramariboletter.com/research-data](https://www.paramariboletter.com/research-data)

Field lists below were taken from the files committed on 31 December 2026. Re-read the live JSON before relying on a field that a later build may have added.

## License and citation

These public research files are content and data. They are licensed under Creative Commons Attribution 4.0 International (CC BY 4.0). The repository [LICENSE-CONTENT](../LICENSE-CONTENT) file links the CC BY 4.0 legal code, lists covered paths, and states the attribution rules. Source code remains under the MIT License in [LICENSE](../LICENSE).

Covered research-data paths include `public/issues/`, `research/`, the `public/*.json` data exports, chart and case JSON, `docs/`, and this documentation.

Preferred citation:

- Issue: `The Paramaribo Letter. "{issue title}." {YYYY-MM-DD}. https://www.paramariboletter.com/issue?id={issue-id}`
- Dataset or ledger export: `The Paramaribo Letter. {dataset or file name}. Retrieved {YYYY-MM-DD}. {canonical URL}`

Name CC BY 4.0, link to https://creativecommons.org/licenses/by/4.0/, and indicate modifications. Where a JSON export has a metadata object, that object may carry `"license": "CC-BY-4.0"`. Ledger `records` stay hash-chained and are not edited to add that field. `catalog.json` remains the issue index described below.

## Open item: no authoritative research API schema

The owner has ruled that an authoritative schema must first be established from the existing ledger, data structures, and API architecture. Until that work is done, these static files are the public data surface. This document is a description of those files. It is not a schema announcement, a versioned API, or a promise that field names will remain frozen.

`scripts/audit_research_site.py` states the same constraint: existing JSON exports remain the source of truth; no duplicate API or schema is generated.

## How to verify the ledgers

See the root [README](../README.md) section "Verify ledger hash chains locally".

```bash
python3 scripts/verify_public_ledgers.py
PYTHONPATH=scripts python3 -m editorial_forecast_ledger verify
```

## `/catalog.json`

- URL: https://www.paramariboletter.com/catalog.json
- File: `public/catalog.json`
- Purpose: Issue index for the homepage, RSS, sitemap, and `llms.txt`.
- Cadence: rewritten when `scripts/publish_letter.py` rebuilds from `public/issues/`. This documentation change does not modify the catalog.
- Integrity: JSON list. Each object currently has `id`, `date`, `kicker`, `title`, `dek`, `cover`, `byline`.
- Limitations: metadata only. Issue bodies live in `public/issues/{id}.body.html`. A catalog change on `main` can trigger subscriber email when the featured issue id is new.

## `/issues/{id}.json`

- Example: https://www.paramariboletter.com/issues/2026-12-25-the-fifty-thousand-wick-printed.json
- Purpose: Per-issue metadata matching the catalog fields.
- Cadence: written when the issue is published. Existing issues are not overwritten by the publisher.
- Fields: `id`, `date`, `kicker`, `title`, `dek`, `cover`, `byline`.
- Limitations: the body is a sibling `.body.html` file, not a field in this JSON.

## `/forecast-intelligence.json`

- URL: https://www.paramariboletter.com/forecast-intelligence.json
- Purpose: Latest Forecast Intelligence snapshot used by `/forecast-intelligence`.
- Cadence: GitHub Action **Forecast Intelligence**, after Emily, currently scheduled at 15:13 and 20:53 UTC. On `main` the same run may append ledger records.
- Top-level fields in the 31 December 2026 file: `schema_version`, `model_version`, `generated_at`, `mode`, `mode_note`, `status`, `executive`, `emily`, `regimes`, `liquidity`, `cycle`, `technicals`, `volume`, `correlations`, `crises`, `forecasts`, `scenarios`, `crypto`, `challenger`, `invalidation`, `ledger`, `backtest`, `evidence`, `institutions`, `emily_hypotheses`, `assumptions`, `rules`, `manifest`, `systemic_monitor`. Later builds also include `license` (`CC-BY-4.0`).
- `executive` includes `headline`, `confidence_grade`, `data_quality`, `facts`, `interpretation`, `contrary_evidence`, `scenario_summary`, `missing_evidence`.
- `forecasts.BTC` and `forecasts.PENGU` include model inputs, events, ranges, timing, and scenarios. Probabilities are model-implied.
- Integrity: `generated_at` should match `public/forecast-ledger.json` after a publish run. The audit script warns if those timestamps differ.
- Limitations: this is a snapshot, not the permanent record. The permanent record is the ledger. On 31 December 2026 01:22:35 UTC the snapshot withheld new issuance because the BTC reference price did not verify.

## `/forecast-ledger.json`

- URL: https://www.paramariboletter.com/forecast-ledger.json
- Canonical chain: `research/forecast-intelligence/ledger.jsonl` (not deployed).
- Purpose: Public export of the Forecast Intelligence hash chain.
- Cadence: rewritten by the Forecast Intelligence publish run when records are appended. The export `generated_at` is the snapshot time.
- Top-level fields: `generated_at`, `entries`, `head_hash`, `records`. Later exports also include `license` (`CC-BY-4.0`) on the wrapper. The `records` array is the hash chain and is not rewritten to add license metadata.
- Record fields: `seq`, `type`, `recorded_at`, `payload`, `prev_hash`, `hash`.
- Current `type` values in the file: `issue`, `resolution`. The loader also allows `revision` and `note`.
- Issue payload fields observed on the first record include `forecast_id`, `forecast_type`, `asset`, `issued_at`, `probability`, `probability_kind`, `event`, `batch_id`, `model_version`, `price_source`, `confidence_grade`, `assumptions`, `invalidation`, `supporting_evidence`, `challenger_review`.
- Resolution payload fields include `forecast_id`, `outcome`, `resolved_on`, `method`, `outcome_source`, `data_as_of`, and for binary hits `brier` and `trigger_close`.
- Integrity: SHA-256 hash chain described in the README. `head_hash` must equal the last record hash. `entries` must equal `records.length`.
- Limitations: as of 31 December 2026 the export has 116 records, 112 issued forecasts, and 4 resolved PENGU forecasts. BTC resolutions: 0. Editorial issue scenarios are not in this ledger.

## `/editorial-forecast-ledger.json`

- URL: https://www.paramariboletter.com/editorial-forecast-ledger.json
- Canonical chain: `research/editorial-forecast-ledger/ledger.jsonl`.
- Purpose: Prospective editorial forecast ledger, separate from Forecast Intelligence.
- Cadence: appended by `scripts/publish_letter.py` when a new issue is published, and rewritten when editorial ledger tools export or resolve the public file. Historical issues are not backfilled.
- Fields: `ledger`, `ledger_version`, `separate_from`, `generated_at`, `entries`, `head_hash`, `hash_rule`, `issued_forecasts`, `score_summary`, `records`. Later exports also include `license` (`CC-BY-4.0`) on the wrapper. The `records` array is the hash chain and is not rewritten to add license metadata.
- `score_summary` includes `n_resolved`, `n_pending`, `n_unscorable`, `n_data_gap`, Brier and log-score fields, baseline fields, and a `note`.
- Integrity: same hash rule as the FI ledger. Verify with `PYTHONPATH=scripts python3 -m editorial_forecast_ledger verify`.
- Limitations: as of 31 December 2026 the chain contains one `note` record (`ledger_opened`) and zero issued forecasts. Field definitions for future issue records are in [editorial-forecast-ledger.md](editorial-forecast-ledger.md).

## `/editorial-forecast-legacy-register.json`

- URL: https://www.paramariboletter.com/editorial-forecast-legacy-register.json
- Purpose: Quotes of historical editorial forecasts extracted from issue HTML. Not part of the live chain.
- Cadence: produced by `extract-legacy`. Not a live scoring feed.
- Top-level fields: `register`, `purpose`, `live_ledger`, `issue_count`, `issues_with_extracted_forecasts`, `issues`. Later exports also include `license` (`CC-BY-4.0`).
- Issue fields include `issue_id`, `issue_slug`, `issue_date`, `kicker`, `title`, `source_page`, `source_body`, `horizon_quotes`, `extracted_forecasts`, `extraction`, `status`, `outcomes_assigned`, `scores_assigned`.
- Extracted forecast objects include `kind`, `quote`, and `status`. Some include `published_probability_pct`.
- Integrity: quotes should be checked against the cited issue HTML. There is no hash chain on this register.
- Limitations: 40 issues, 34 with extracted forecasts, all marked unscorable. No horizon timestamps were invented. No outcomes or scores are assigned.

## `/emily-history.json`

- URL: https://www.paramariboletter.com/emily-history.json
- Purpose: One row per Emily snapshot day.
- Cadence: **Emily daily market update**, scheduled at 14:37 and 20:23 UTC.
- Row fields observed on the latest row: `updated_at`, `btc_price_usd`, `btc_dominance`, `rotation`, `vulnerability`, `active`, `equity_rates_divergence`, and on later rows `forced_deleveraging_risk`, `treasury_top_holder_share_pct`, `treasury_total_btc`.
- Integrity: compare `updated_at` with `public/emily-live.js`. There is no hash chain.
- Limitations: earlier rows omit fields that later snapshots added. Vulnerability and active panic are indices. The live object used by the Emily page is the JavaScript assignment in `/emily-live.js`, not this JSON file.

## `/charts/catalog.json`

- URL: https://www.paramariboletter.com/charts/catalog.json
- Purpose: Chart desk index.
- Cadence: updated when a chart pack is published with an issue or follow-up.
- Entry fields: `id`, `date`, `kicker`, `title`, `dek`, `asOf`, `cadence`, `thesis`, `stakes`, `levels`, `letterId`, `letterUrl`, `letterLabel`, `subscribeHook`, `sourceNote`, and usually `packUrl`.
- Limitations: as of 31 December 2026 the catalog has 18 entries. Two older entries (`2026-09-22-87k-breakout`, `2026-08-31-weekly`) omit `packUrl` even though matching files exist under `/charts/packs/`.

## `/charts/packs/{id}.json`

- Example: https://www.paramariboletter.com/charts/packs/2026-12-25-the-fifty-thousand-wick-printed.json
- Purpose: Chart desk pack for one note.
- Cadence: written with the corresponding chart publication. Packs are not a live price API.
- Fields: catalog fields plus `briefs`. Each brief has `id`, `asset`, `headline`, `lede`, `bodyHtml`, `charts`.
- Integrity: `sourceNote` names the series used for that pack. There is no hash chain.
- Limitations: packs freeze a research date. Later market moves are not written back into an old pack.

## `/charts/atlas.json`

- URL: https://www.paramariboletter.com/charts/atlas.json
- Purpose: Long-horizon chart briefs.
- Cadence: rebuilt by the Emily daily workflow via `scripts/build_chart_atlas.py`.
- Fields: `schemaVersion`, `date`, `asOf`, `dek`, `sourceNote`, `briefs`.
- `sourceNote` currently cites Coin Metrics Community API, OKX public market data, and Deribit public book summaries.
- Limitations: atlas history is fetched for the build; the file is a rendered brief, not a full raw download.

## `/cases/catalog.json` and `/cases/{id}.json`

- Catalog: https://www.paramariboletter.com/cases/catalog.json
- Example case: https://www.paramariboletter.com/cases/1972-sees-candies.json
- Purpose: Desk case-study index and per-case documents.
- Cadence: updated when a case is added.
- Catalog fields: `id`, `date`, `kicker`, `title`, `dek`, `investors`, `companies`, `themes`, `readingMinutes`.
- Case document fields include those plus `subtitle`, `summaryHtml`, `toc`, `timeline`, `figures`, `bodyHtml`, `sources`, `disclaimer`.
- Limitations: five cases in the current catalog. These are research notes, not forecast-ledger records.

## `/controller-tail-risk-oos-results.json`

- URL: https://www.paramariboletter.com/controller-tail-risk-oos-results.json
- Source: `docs/audits/controller-tail-risk-oos-results.json`
- Human page: https://www.paramariboletter.com/controller-tail-risk-oos
- Purpose: Machine-readable results of the 31 December 2026 Controller tail-risk out-of-sample evaluation.
- CSV tables: https://www.paramariboletter.com/controller-tail-risk-oos-crash-weeks.csv, https://www.paramariboletter.com/controller-tail-risk-oos-weekly-scores.csv, https://www.paramariboletter.com/controller-tail-risk-oos-controller-horizons.csv
- Paths: `/controller-tail-risk-oos-results.json`, `/controller-tail-risk-oos-crash-weeks.csv`, `/controller-tail-risk-oos-weekly-scores.csv`, `/controller-tail-risk-oos-controller-horizons.csv`
- Limitations: evaluation only. Live forecasts and ledger records were not changed. JSON exports stay out of the sitemap.

## `/emily-vulnerability-index-eval-results.json`

- URL: https://www.paramariboletter.com/emily-vulnerability-index-eval-results.json
- Source: `docs/audits/emily-vulnerability-index-eval-results.json`
- Human page: https://www.paramariboletter.com/emily-vulnerability-index-eval
- Purpose: Machine-readable results of the 31 December 2026 Emily vulnerability-index evaluation.
- CSV table: https://www.paramariboletter.com/emily-vulnerability-index-eval-scores.csv
- Paths: `/emily-vulnerability-index-eval-results.json`, `/emily-vulnerability-index-eval-scores.csv`
- Limitations: the live index has no published outcome or horizon. Evaluation targets were defined by the protocol. Published Emily scores were not changed. JSON exports stay out of the sitemap.

## `/feed.xml`

- URL: https://www.paramariboletter.com/feed.xml
- Purpose: RSS 2.0 list of recent issues.
- Cadence: rebuilt by `scripts/build_feeds.py` from `catalog.json`. Up to 50 items.
- Fields: channel `title`, `link`, `description`, `language`, `atom:link`, `docs`; item `title`, `link`, `guid`, `pubDate`, `description`.
- Integrity: the first item should match `catalog.json[0]`. The audit script warns if it does not.
- Limitations: dek text only. Full issue HTML is on the issue URL.

## `/sitemap.xml`

- URL: https://www.paramariboletter.com/sitemap.xml
- Purpose: Indexable HTML URLs on the canonical host.
- Cadence: rebuilt by `scripts/build_feeds.py`.
- Fields: `loc`, optional `lastmod`, `priority`.
- Limitations: JSON exports are intentionally omitted. Use this documentation, `/research-data`, `/forecast-intelligence`, and `/llms.txt` to find them.

## `/robots.txt`

- URL: https://www.paramariboletter.com/robots.txt
- Purpose: Crawl rules and sitemap location.
- Cadence: hand-maintained.
- Limitations: allows `/` except listed private or helper paths. It does not list every JSON export.

## `/llms.txt` and `/llms-full.txt`

- URLs: https://www.paramariboletter.com/llms.txt and https://www.paramariboletter.com/llms-full.txt
- Purpose: Concise and full machine-oriented maps of human pages and data endpoints.
- Cadence: generated by `scripts/build_feeds.py` from `catalog.json` and the static page list. The generator reads the catalog and never writes it.
- Limitations: these files are discovery aids. They are not a research API and they do not replace the ledgers.

## Related JavaScript exports

These are public and machine-readable, but they are JavaScript assignments rather than JSON endpoints:

- `/emily-live.js` — `window.EMILY_LIVE`
- `/desk/live.js` — `window.DESK_LIVE`, refreshed by the weekday equity-desk workflow
- `/emily-research-ledger.js` — registered hypotheses and desk rules

## What this surface does not provide

- No authenticated research API.
- No guarantee that a field is a calibrated probability.
- No subscriber counts, traffic numbers, or performance claims.
- No write access. These files are published by repository builds.
