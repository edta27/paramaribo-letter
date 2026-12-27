# Research and website audit automation

This is a **read-only** quality gate. It runs lightweight forecast/data checks daily at 15:25 UTC, broader SEO/editorial/growth checks on Sundays at 16:25 UTC, and the full audit on demand or on relevant pull requests. GitHub Actions cron uses UTC; local Texas clock times shift with daylight saving time. Scheduled runs begin only after this workflow is merged into the default branch. It never changes the forecast ledger, fetches paid data, sends subscriber emails, publishes issues, merges pull requests, or writes to the website.

Run locally: `python3 scripts/audit_research_site.py --scope daily --output audit-output/research-site-audit.json` or use `--scope weekly` / `--scope all`. No AI model or API tokens are required.

The downloadable workflow artifact contains JSON findings and readiness metrics:

- **Forecast resolution and scoring:** counts unique issued/resolved/unresolved IDs and checks ledger export structure. The existing Forecast Intelligence scheduled workflow remains responsible for evidence-based resolution and scoring; this audit does **not** resolve forecasts or assert calibration.
- **Data quality and website health:** checks publication timestamps, JSON consistency and expected public assets. This is a repository check, **not** a live HTTP uptime or Vercel deployment test.
- **SEO and machine-readable research:** checks sitemap, robots.txt, metadata and authoritative public JSON files. It does **not** establish actual Google indexing or AI citations.
- **Editorial and contradiction checks:** verifies catalog and RSS consistency. Semantic fact-checking and source-level contradictions still require editorial review.
- **Growth analytics and subscriber tracking:** checks subscription entry point and Vercel Analytics instrumentation; provider-side visits, confirmed signups and conversion rates are unavailable without authorized read-only access.

Errors fail the workflow; warnings and information are included in the artifact without blocking. Reports are diagnostic and must not be interpreted as market forecasts or evidence of predictive skill.

## Follow-on integrations (not yet enabled)

1. Read-only production URL and Vercel deployment checks with timeout/retry.
2. Provider-authorized Search Console and analytics metrics, aggregated without subscriber PII.
3. Editorial source reconciliation and contradiction checks on new drafts, requiring manual approval.
4. Model scoring dashboard backed by resolved, source-verified observations and a matched benchmark.

All new write-capable workflows require separate review and approval.
