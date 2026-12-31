# Emily vulnerability-index evaluation

Evaluation-only harness for Emily's panic vulnerability score, active-panic score, and related stored risk readings.

- Protocol and split: `protocol.py` (frozen 2026-12-31 before test scoring)
- Fixtures: `fixtures/2026-12-31/` plus reused OHLC in `scripts/tail_risk_eval/fixtures/2026-12-31/`
- Fetch (optional, network): `PYTHONPATH=scripts python3 -m emily_vuln_eval.fetch_fixtures`
- Run: `PYTHONPATH=scripts python3 -m emily_vuln_eval`
- Report: `docs/audits/emily-vulnerability-index-eval.md`

This package does not update Emily, rewrite published scores, issue forecasts, or publish. Tests read the committed fixtures and do not use the network.
