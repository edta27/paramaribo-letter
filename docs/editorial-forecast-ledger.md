# Editorial forecast ledger

This ledger records quantitative forecasts published in newsletter issues. It is
separate from the Forecast Intelligence ledger (`public/forecast-ledger.json` and
`research/forecast-intelligence/ledger.jsonl`). Controller/FI records are not
copied here, and editorial scenario weights are not written into the FI ledger.

The live editorial ledger is prospective. A forecast belongs in it only if it is
recorded before or at publication, with a measurable event and a fixed evaluation
horizon. Historical issues are not backfilled.

## Files

| Path | Role |
|---|---|
| `research/editorial-forecast-ledger/ledger.jsonl` | Canonical append-only hash chain. Not deployed (`.vercelignore` excludes `/research`). |
| `public/editorial-forecast-ledger.json` | Public export of the same chain. Served as a static file. Not linked from navigation or the sitemap in this change. |
| `research/editorial-forecast-ledger/legacy-register.json` | Quoted historical editorial forecasts. Not part of the live chain. |
| `public/editorial-forecast-legacy-register.json` | Public copy of the legacy register. Also not added to navigation or the sitemap. |
| `docs/editorial-forecast-ledger.md` | Field definitions and operating rules. |

This is not a sitewide JSON research API.

## Hash chain

Each JSONL line is one record:

```text
{seq, type, recorded_at, payload, prev_hash, hash}
```

`hash` is SHA-256 of the canonical JSON object `{seq, type, recorded_at, payload, prev_hash}`
with sorted keys and no extra whitespace. The genesis `prev_hash` is 64 zeros.
This is the same rule used by `scripts/forecast_intelligence/ledger.py`.

Record types:

- `note` — ledger opening or other non-forecast annotation
- `issue` — a forecast recorded before or at publication
- `correction` — a new dated entry; the original line is never edited
- `resolution` — outcome, evidence and scores after the horizon ends

An `issue` record whose `recorded_at` is after `horizon.end` is rejected. A late write is not a prospective forecast.

Verify with:

```bash
python3 -m editorial_forecast_ledger verify
```

from the `scripts/` directory, or:

```bash
PYTHONPATH=scripts python3 -m editorial_forecast_ledger verify
```

## Issued forecast fields

| Field | Meaning |
|---|---|
| `forecast_id` | Stable ID, unique in this ledger. Editorial IDs start with `ED-`. |
| `issue_id` / `issue_slug` | Newsletter issue identifiers. |
| `issued_at` | UTC ISO 8601 timestamp when the forecast was issued. |
| `research_data_cutoff` | UTC ISO 8601 timestamp of the research freeze. Must not be after `issued_at`. |
| `asset` | Asset the forecast is about, for example `BTC`. |
| `forecast_kind` | `binary` or `mece_categorical`. |
| `mutually_exclusive` / `exhaustive` | Whether outcomes cannot co-occur and whether they cover every result. |
| `calibration_label` | `uncalibrated_judgmental`, `uncalibrated_model`, or `calibrated`. Editorial scenario weights are `uncalibrated_judgmental` unless a later review establishes otherwise. |
| `horizon.start` / `horizon.end` | Fixed UTC evaluation window. Date-only values are rejected. `horizon.start` must not be before `issued_at`. |
| `outcomes[]` | Published outcomes, each with `outcome_id`, `label`, probabilities, and a measurable `event`. |
| `published_probability_pct` | The percent exactly as published. |
| `probability` | The same weight as a fraction in `[0, 1]`. |
| `event.source` | Venue, for example `coinbase` or `bitstamp`. |
| `event.product` | Product, for example `BTC-USD`. |
| `event.reference_price_type` | `completed_utc_daily_close`, `intraday_touch`, `utc_daily_high`, or `utc_daily_low`. Closes and wicks are not interchangeable. |
| `event.threshold` | Numeric level. |
| `event.comparison` | `gt`, `gte`, `lt`, `lte`, or `eq`. |
| `event.window` | `any_in_horizon`, `all_in_horizon`, `horizon_end`, or `first_qualifying`. |
| `event.all_of` / `event.any_of` | Compound clauses when one published path needs more than one close condition. |
| `resolution.rule` | How the published outcomes map onto the price path. |
| `resolution.data_source` | Named resolution series. |

Mutually exclusive exhaustive sets must sum to 100% within 0.51 percentage points.

## Corrections

A correction is a new `correction` record. It must name the original `forecast_id`,
give a reason, and supply a full `replacement` payload. The original `issue` line
stays in the chain. Published probabilities may change only when the reason
includes `recording_error_vs_published_issue`, meaning the ledger copy did not
match the issue. A later change of mind is a new forecast, not a correction.

## Resolution and scoring

The resolver reads recorded daily prices. Tests use fixtures and do not open a
network connection. An optional live path can fetch free public Coinbase Exchange
or Bitstamp OHLC. This change does not run that live path against production.

A forecast is `pending` until `horizon.end` and the required completed bars exist.
Missing bars after the horizon are `data_gap`. If mutually exclusive outcomes
both hold, or an exhaustive set has no holder, the entry is `unscorable`.

Resolved scores:

- Multi-category Brier: \(\sum_k (p_k - o_k)^2\), range 0 to 2
- Binary Brier on the first listed outcome, for `binary` forecasts
- Log score: \(\ln p(\text{realized})\), with a floor of \(10^{-15}\)
- Uniform baseline: \(1/K\) on each outcome
- Climatology baseline: frequencies from earlier resolved forecasts with the same
  outcome IDs; if none exist, the report falls back to uniform and says so

Averages include resolved forecasts only, and they report sample size. Pending
and unscorable entries are listed separately. They never count as correct.

## Legacy register

`legacy-register.json` quotes scenario tables, named weights and probability
tables from `public/issue-pages/*.html`. Each extracted item is marked
`legacy_not_prospectively_recorded` and `unscorable`. If the issue itself said
the paths were not a calendar, or no calendar end was published, the item is
also `unscorable_no_fixed_horizon`. No outcome or score is assigned. Published
horizon language is stored as a quote; it is not converted into invented
timestamps.

## Draft checks

```bash
PYTHONPATH=scripts python3 -m editorial_forecast_ledger validate --draft path/to/forecast.json
PYTHONPATH=scripts python3 -m editorial_forecast_ledger validate --flag-only --draft path/to/issue.html
```

Default validation exits non-zero when a live entry is missing a measurable
event, a fixed horizon, a resolution source, or probabilities that match the
declared structure. `--flag-only` prints the same problems and exits 0 so a
draft can be reviewed without blocking.

## What this ledger does not do

- It does not modify historical issues, `public/catalog.json`, or the FI ledger.
- It does not score Issue 40 or any other already published issue.
- It does not claim calibration from a small sample.
