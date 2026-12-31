# Independent verification of the 31 December 2026 due-diligence findings

Verification date: 31 December 2026.  
Baseline: `origin/main` at `320d69142ea6271bb4843773875113a52eb6f2b6` (`Refresh Forecast Intelligence data`, 2026-12-31 01:23:11 UTC).  
Live site checks: `https://www.paramariboletter.com` and `https://paramaribo-letter.vercel.app` at about 11:09 UTC.

This note records an independent check of nine technical claims from the 53.4/100 evaluation. Each claim is marked TRUE, FALSE, or PARTIAL against the repository and, where relevant, the live site. Historical ledger records were read only. No forecast, ledger line, issue, or `public/catalog.json` file was changed for this verification.

## Summary

| # | Claim | Verdict |
|---|---|---|
| 1 | `forecast-ledger.json` is SHA-256 hash-chained, 116 records, 0 chain breaks; written by ~43 automated bot commits | PARTIAL |
| 2 | Only 4 of 112 live ledger forecasts have resolved, all 4 correlated PENGU upside triggers on 30 Dec 2026; 0 BTC forecasts resolved | TRUE |
| 3 | None of the 40 editorial issues' scenario forecasts are recorded in the ledger; Issue 40's scenario weights (8%/26%/58%/8%) have no fixed calendar horizon | TRUE |
| 4 | The 48-week BTC/PENGU audit is a retrospective rule reconstruction, not live forecasts, and missed 9/9 weeks with >20% PENGU drops (22.4% avg error, 31.4% max) | TRUE |
| 5 | `challenger.py` blocked new forecast issuance on 30 Dec 2026 over a CoinMetrics BTC reference-price conflict (`CH-01`) | PARTIAL |
| 6 | Issue pages are SSR via Vercel Edge `middleware.js`; `/sitemap.xml` and `/feed.xml` work; `/llms.txt` returns 404; `/btc-pengu-forecast-audit` and `/forecast-ledger.json` are missing from the sitemap; `paramaribo-letter.vercel.app` serves duplicate 200 HTML instead of a 301; check canonical tags | TRUE |
| 7 | No root `README.md` and no `LICENSE` in the repo | TRUE |
| 8 | ~30 `.codex/agents` files modeled on named external analysts | PARTIAL |
| 9 | No named human author/editor on the public site | PARTIAL |

## 1. Ledger chain, record count, and bot commits — PARTIAL

**TRUE:** the permanent ledger is SHA-256 hash-chained, has 116 records, and has 0 chain breaks.

**PARTIAL:** "~43 automated bot commits" matches the commit count on `public/forecast-ledger.json` (43), but only 41 of those commits are from `forecast-intelligence-bot`. The canonical append-only file `research/forecast-intelligence/ledger.jsonl` changed in 5 commits.

### Commands and output

Independent re-hash of `research/forecast-intelligence/ledger.jsonl` using the same canonical JSON and SHA-256 rule as `scripts/forecast_intelligence/ledger.py` lines 26-29:

```text
jsonl lines 116
jsonl breaks 0 []
jsonl head 22819e39e650dab24b64c033410ff257c9156104410031fe2a2b2b45f5024c66
public entries field 116 records 116 head 22819e39e650dab24b64c033410ff257c9156104410031fe2a2b2b45f5024c66
public breaks []
heads match True
official load count 116
```

The official loader `ledger.load()` also accepted all 116 lines.

```text
$ git log --oneline -- public/forecast-ledger.json | wc -l
43
$ git log --format='%an' -- public/forecast-ledger.json | sort | uniq -c
      2 Claude
     41 forecast-intelligence-bot
$ git log --oneline -- research/forecast-intelligence/ledger.jsonl | wc -l
5
$ git log --format='%an' --author='forecast-intelligence-bot' | wc -l
41
```

`ledger.jsonl` writes:

```text
320d691 2026-12-31 Refresh Forecast Intelligence data
71fd331 2026-12-28 Refresh Forecast Intelligence data
f8dd5ee 2026-12-21 Refresh Forecast Intelligence data
9758d8d 2026-12-14 Refresh Forecast Intelligence data
a32134c 2026-12-12 Refresh Forecast Intelligence data
```

## 2. Resolved live forecasts — TRUE

112 issued forecasts, 4 resolutions, all four PENGU `daily_close_at_or_above` triggers on 2026-12-30, zero BTC resolutions.

```text
issued forecasts 112
resolved 4
 RES FI-2026W51-PENGU-above-110-30d PENGU daily_close_at_or_above 2026-12-30 1 0.0035486822867317165
 RES FI-2026W51-PENGU-above-110-90d PENGU daily_close_at_or_above 2026-12-30 1 0.0035486822867317165
 RES FI-2026W53-PENGU-above-110-30d PENGU daily_close_at_or_above 2026-12-30 1 0.0035486822867317165
 RES FI-2026W53-PENGU-above-110-90d PENGU daily_close_at_or_above 2026-12-30 1 0.0035486822867317165
btc resolved 0
open 108 btc issued 56 pengu issued 56
types Counter({'issue': 112, 'resolution': 4})
```

The four resolutions are the last four ledger records, `seq` 113-116, recorded at `2026-12-31T01:22:35Z`. They share one trigger close. That is consistent with four correlated PENGU upside contracts, not four independent market events.

## 3. Editorial scenario forecasts are absent from the ledger — TRUE

All 112 issued IDs start with `FI-`. Batches are only `FI-2026W50` through `FI-2026W53` for BTC and PENGU. No editorial issue ID appears in the ledger.

```text
$ ls public/issues/*.json | wc -l
40
forecast id prefixes ['FI']
any non-FI ids []
batches ['FI-2026W50-BTC', 'FI-2026W50-PENGU', 'FI-2026W51-BTC', 'FI-2026W51-PENGU', 'FI-2026W52-BTC', 'FI-2026W52-PENGU', 'FI-2026W53-BTC', 'FI-2026W53-PENGU']
```

Issue 40 (`public/issues/2026-12-25-the-fifty-thousand-wick-printed.json`, kicker `Vol. 1 · Issue 40`) publishes weights 8% / 26% / 58% / 8% in `public/issue-pages/2026-12-25-the-fifty-thousand-wick-printed.html` lines 156-166. Line 157 states: "They are not a calendar. A reader can score them by the closes, not by a date." The confirm/invalidate cells are close conditions, with no horizon end date.

## 4. BTC/PENGU 48-week audit — TRUE

`public/btc-pengu-forecast-audit.html` is a retrospective reconstruction. Line 100: "The test compares rules reconstructed from historical data. The site's live forecast record is tracked separately." Line 245: "The price source and comparison rules were chosen after seeing market history. Even though each estimate uses only earlier prices, these are retrospective results."

The nine orange PENGU weeks, recomputed from the published chart titles:

```text
pengu orange 9
  2026-01-28 • 21.4%
  2026-02-04 • 30.8%
  2026-05-13 • 15.1%
  2026-05-27 • 20.4%
  2026-06-03 • 19.0%
  2026-09-09 • 16.1%
  2026-10-07 • 19.9%
  2026-11-11 • 27.4%
  2026-12-02 • 31.4%
avg 22.38888888888889 max 31.4 all positive True
```

Average absolute error 22.4%, maximum 31.4%, and the model low was too high in all nine weeks. This check used the published weekly table and chart. It did not re-download the Equibles history cited on the page.

The live ledger is a separate object: Forecast Intelligence IDs, not these 48 reconstructed weekly-low rules.

## 5. Challenger CH-01 block over a CoinMetrics reference-price conflict — PARTIAL

**TRUE:** Challenger finding `CH-01` is a high-severity data-integrity block when the BTC reference check fails. The live publication currently withholds new forecasts for that reason.

**FALSE as dated:** the committed 30 December UTC runs did **not** block. The first blocked snapshot on `main` is 31 December 2026 01:22:35 UTC.

On `main`, `challenger.py` lines 131-134 raise a high `data_integrity` finding when `reference_check` fails. Finding IDs are sequential, so that finding is `CH-01` when it is the first recorded challenge. `controller.py` lines 454 and 580-582 skip issuance when that high data-integrity finding is present or the reference check fails.

Published snapshot `public/forecast-intelligence.json` (`generated_at` 2026-12-31T01:22:35Z):

```text
headline: Controller withheld new forecasts: the reference price did not verify.
blocked_issuance: True
CH-01 data_integrity high
evidence: ['coinmetrics:btc_close conflicts with another source']
```

Live fetch of `https://www.paramariboletter.com/forecast-intelligence.json` returned the same generated_at, headline, and CH-01 evidence.

Prior committed snapshots:

| Commit | generated_at | blocked | CoinMetrics close | CoinGecko live |
|---|---|---|---|---|
| `4f68f25` | 2026-12-30T01:41:21Z | False | 48051.74 @ 2026-12-30T00:00:00Z | 48180 |
| `60f5d0c` | 2026-12-30T21:16:50Z | False | 48051.74 @ 2026-12-30T00:00:00Z | 48345 |
| `320d691` | 2026-12-31T01:22:35Z | True | 49853.65 @ 2026-12-31T00:00:00Z | 51494 |

Root cause of the 31 December block is recorded in the pull request: the completed CoinMetrics UTC close was compared with live/intraday prints about 1.1-1.4 hours later, after BTC had moved just over the unchanged 3% tolerance. Same-day CoinGecko and CoinMetrics daily closes differed by about 0.22%.

## 6. SSR, sitemap, feeds, duplicate domain, canonicals — TRUE

`middleware.js` lines 56-67 rewrite `/issue?id=` to prerendered `/issue-pages/{id}` HTML. Live `/issue?id=2026-12-25-the-fifty-thousand-wick-printed` returned HTTP 200 with the issue title, canonical tag, and scenario weights in the first HTML response.

Live status at 11:09 UTC:

| URL | Status |
|---|---|
| `https://www.paramariboletter.com/sitemap.xml` | 200 |
| `https://www.paramariboletter.com/feed.xml` | 200 |
| `https://www.paramariboletter.com/llms.txt` | 404 |
| `https://www.paramariboletter.com/btc-pengu-forecast-audit` | 200 |
| `https://www.paramariboletter.com/forecast-ledger.json` | 200 |
| `https://paramaribo-letter.vercel.app/` | 200, no redirect |
| `https://paramaribo-letter-newsletter.vercel.app/` | 200, no redirect |

`public/sitemap.xml` lists 40 issue URLs and `/forecast-intelligence`, and does not list `/btc-pengu-forecast-audit` or `/forecast-ledger.json`. Live sitemap matched.

Canonical tags on the www host point at `https://www.paramariboletter.com/...`. The vercel.app homepage also canonicalizes to `https://www.paramariboletter.com/`, but still serves HTTP 200 HTML with the same ETag as the canonical host (`c841b8326ca3ac7fb95cea767f397cde`). That is duplicate 200 content, not a 301.

## 7. Root README and LICENSE — TRUE

```text
$ ls README.md LICENSE LICENSE.md COPYING
ls: cannot access 'README.md': No such file or directory
ls: cannot access 'LICENSE': No such file or directory
ls: cannot access 'LICENSE.md': No such file or directory
ls: cannot access 'COPYING': No such file or directory
```

`public/README.md` exists and is a site/deploy note. It is not a root repository README, and it still names the vercel.app hosts as the live site.

## 8. `.codex/agents` files modeled on named external analysts — PARTIAL

There are 31 agent TOML files under `.codex/agents/`, plus `.codex/config.toml`. About 30 agent files is a fair count. They are not all modeled on named external analysts.

13 files name an external person or firm in the description: Bang/BangXBT, Bitwise, Capriole/Charles Edwards, Nic Carter, Benjamin Cowen, CryptoQuant/Ki Young Ju, Glassnode, Hasu, Arthur Hayes, Killa, Leopold Aschenbrenner, Murad, Lyn Alden.

The other 18 are internal desk roles (research director, filings, marketing, and similar).

## 9. Named human author/editor on the public site — PARTIAL

Issue JSON bylines are uniformly `"The Paramaribo Letter"` (40/40). Research pages scanned outside `public/marketing/` contain no `Shan Ho` string. Homepage JSON-LD names the organization, not a person.

`public/marketing/` is deployed with the site and does name Shan Ho, for example `public/marketing/linkedin-launch.md` line 4: `Author: Shan Ho`. Those marketing notes are not in the sitemap and are not the issue byline. The public research publication still has no named human author or editor on the issue pages.

## Remaining weaknesses confirmed by this verification

- Editorial scenario weights are not in a prospective, hash-chained ledger with fixed horizons.
- Only 4 of 112 live FI forecasts have resolved, all correlated PENGU upside triggers.
- The 48-week audit remains retrospective.
- Sitemap, `/llms.txt`, duplicate vercel.app hosts, root README/LICENSE, and public authorship are unchanged by this verification.
- Challenger correctly failed closed on 31 December, but the published CH-01 reason did not name the conflicting sources, values, timestamps, or tolerance.

## Out of scope for this note

This verification does not score the publication, resolve forecasts, or alter the ledger. The CoinMetrics alignment fix is a separate code change on the same branch.
