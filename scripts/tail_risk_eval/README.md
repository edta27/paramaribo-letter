# Tail-risk out-of-sample evaluation

Evaluation-only harness for Controller and weekly-low tail forecasts.

- Protocol and split: `protocol.py` (frozen 2026-12-31 before test scoring)
- Fixtures: `fixtures/2026-12-31/`
- Fetch (optional, network): `PYTHONPATH=scripts python3 -m tail_risk_eval.fetch_ohlc`
- Run: `PYTHONPATH=scripts python3 -m tail_risk_eval`
- Report: `docs/audits/controller-tail-risk-oos.md`

This package does not issue forecasts or write ledger records. Tests read the committed fixtures and do not use the network.
