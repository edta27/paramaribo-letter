"""Shared fixtures for editorial ledger tests. Prices are recorded, not fetched."""

from __future__ import annotations

from datetime import datetime, timezone

NOW = datetime(2026, 12, 31, 12, 0, tzinfo=timezone.utc)
AFTER = datetime(2027, 1, 8, 0, 0, tzinfo=timezone.utc)


def close_event(threshold, comparison="gt", window="any_in_horizon"):
    return {
        "source": "coinbase",
        "product": "BTC-USD",
        "reference_price_type": "completed_utc_daily_close",
        "threshold": threshold,
        "comparison": comparison,
        "window": window,
    }


def mece_forecast(**overrides):
    payload = {
        "forecast_id": "ED-TEST-MECE-1",
        "issue_id": "2026-12-31-test-issue",
        "issue_slug": "2026-12-31-test-issue",
        "issued_at": "2026-12-31T14:05:00Z",
        "research_data_cutoff": "2026-12-31T14:00:00Z",
        "asset": "BTC",
        "forecast_kind": "mece_categorical",
        "calibration_label": "uncalibrated_judgmental",
        "mutually_exclusive": True,
        "exhaustive": True,
        "horizon": {"start": "2027-01-01T00:00:00Z", "end": "2027-01-07T23:59:59Z"},
        "resolution": {
            "rule": (
                "Use completed Coinbase BTC-USD UTC daily closes in the horizon. "
                "If any close is above 110, outcome A. Else if any close is above 100, outcome B. "
                "Else if any close is below 90, outcome C. Else outcome D."
            ),
            "data_source": "coinbase_exchange_btc_usd_utc_daily_close",
        },
        "outcomes": [
            {"outcome_id": "A", "label": "Above 110", "published_probability_pct": 10, "probability": 0.10,
             "event": close_event(110, "gt")},
            {"outcome_id": "B", "label": "Above 100 but not above 110", "published_probability_pct": 20, "probability": 0.20,
             "event": {"all_of": [close_event(100, "gt"), close_event(110, "lte", "all_in_horizon")]}},
            {"outcome_id": "C", "label": "Below 90", "published_probability_pct": 15, "probability": 0.15,
             "event": {"all_of": [close_event(90, "lt"), close_event(100, "lte", "all_in_horizon")]}},
            {"outcome_id": "D", "label": "Between 90 and 100 inclusive", "published_probability_pct": 55, "probability": 0.55,
             "event": {"all_of": [close_event(90, "gte", "all_in_horizon"), close_event(100, "lte", "all_in_horizon")]}},
        ],
    }
    payload.update(overrides)
    return payload


def binary_forecast(**overrides):
    payload = {
        "forecast_id": "ED-TEST-BIN-1",
        "issue_id": "2026-12-31-test-issue",
        "issue_slug": "2026-12-31-test-issue",
        "issued_at": "2026-12-31T14:05:00Z",
        "research_data_cutoff": "2026-12-31T14:00:00Z",
        "asset": "BTC",
        "forecast_kind": "binary",
        "calibration_label": "uncalibrated_judgmental",
        "mutually_exclusive": True,
        "exhaustive": True,
        "horizon": {"start": "2027-01-01T00:00:00Z", "end": "2027-01-07T23:59:59Z"},
        "resolution": {
            "rule": "Yes if any completed Coinbase BTC-USD UTC daily close in the horizon is above 100.",
            "data_source": "coinbase_exchange_btc_usd_utc_daily_close",
        },
        "outcomes": [
            {"outcome_id": "yes", "label": "Close above 100", "published_probability_pct": 30, "probability": 0.30,
             "event": close_event(100, "gt")},
            {"outcome_id": "no", "label": "No close above 100", "published_probability_pct": 70, "probability": 0.70,
             "event": close_event(100, "lte", "all_in_horizon")},
        ],
    }
    payload.update(overrides)
    return payload


def week_prices(closes):
    days = [f"2027-01-0{i}" for i in range(1, 8)]
    return {
        "source": "coinbase",
        "product": "BTC-USD",
        "asset": "BTC",
        "closes": [{"date": d, "close": c, "high": c + 1, "low": c - 1} for d, c in zip(days, closes)],
    }
