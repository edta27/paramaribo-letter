"""Prospective editorial forecast ledger for newsletter scenario weights.

This package is separate from Forecast Intelligence (`scripts/forecast_intelligence`).
It records quantitative editorial forecasts before or at publication, verifies an
append-only SHA-256 hash chain, and scores only resolved, objectively measurable
entries. Historical issues are never backfilled into the live ledger.
"""

LEDGER_VERSION = "efl-1.0.0"
