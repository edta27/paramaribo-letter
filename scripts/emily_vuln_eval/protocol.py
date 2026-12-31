"""Pre-registered evaluation protocol for Emily's vulnerability / Panic Meter scores.

Every constant in this module was fixed on 2026-12-31 before any held-out test
score was computed. Do not edit these values to improve retrospective results.

The live Emily updater, published history, Panic Meter, forecasts, Q1 2027
timeline, and ledgers are out of scope and must not be changed by this
evaluation.
"""

from __future__ import annotations

from datetime import date

PROTOCOL_ID = "emily-vulnerability-eval-2026-12-31"
PROTOCOL_FROZEN_ON = date(2026, 12, 31)
PROTOCOL_NOTE = (
    "Frozen before test-period scoring. Development scores may be inspected. "
    "Held-out test scores are computed once with these parameters and reported as-is."
)

# ---------------------------------------------------------------------------
# What the published index claims. Copied from public/emily.html, public/emily.js,
# and scripts/update_emily.py. Not rewritten to create a forecast target.
# ---------------------------------------------------------------------------
CLAIMED_MEASURE = (
    "Panic vulnerability asks whether an unexpected event could travel through "
    "the market quickly and whether available liquidity could absorb it. "
    "The code comment says vulnerability measures how quickly a future shock "
    "could propagate, and is deliberately separate from evidence that a panic "
    "is already underway."
)
CLAIMED_NOT = (
    "The vulnerability meter is not a crash probability. Weights and bands on "
    "the related proposed systemic index are described as unvalidated and not "
    "probabilities. Active panic uses evidence that usually appears only after "
    "a panic begins."
)
CLAIMED_HORIZON = None  # no fixed horizon is published
HORIZON_STATEMENT = (
    "No measurable outcome and no fixed horizon are published for the "
    "vulnerability score. Evaluation targets below are defined by this "
    "protocol. They are not Emily's stated intent."
)

# ---------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------
PRIMARY_VENUE = "coinbase"
BACKUP_VENUE = "bitstamp"
LAST_COMPLETE_UTC_DAY = date(2026, 12, 30)
FIXTURE_DIR_NAME = "2026-12-31"
OHLC_FIXTURE_ROOT = "scripts/tail_risk_eval/fixtures/2026-12-31"
FRED_LAG_DAYS = 1  # conservative: daily FRED prints treated as available next UTC day
CONSUMER_LAG_DAYS = 35  # monthly PCE / income / saving / sentiment, conservative release lag
HY_OAS_SERIES = "BAMLH0A0HYM2"
# FRED currently publishes only a short ICE BofA HY OAS window. Reconstruction
# that needs HY cannot start before that window plus the 45-day live lookback.

# ---------------------------------------------------------------------------
# Evaluation targets. Defined here because the index has no published outcome.
# Drawdown uses subsequent daily lows versus the origin close.
# ---------------------------------------------------------------------------
BTC_DD_7D_20 = ("btc_dd_7d_20", 7, 0.20)
BTC_DD_30D_20 = ("btc_dd_30d_20", 30, 0.20)
BTC_DD_30D_30 = ("btc_dd_30d_30", 30, 0.30)
RV_SPIKE_HORIZON_DAYS = 7
RV_TRAIL_DAYS = 30
RV_SPIKE_MULTIPLE = 1.75
RV_SPIKE_FLOOR_ANN = 0.70  # 70% annualized, using 365-day crypto year
HY_WIDEN_HORIZON_DAYS = 30
HY_WIDEN_PP = 0.50  # 50 basis points, FRED units are percentage points

PRIMARY_TARGETS = (
    "btc_dd_7d_20",
    "btc_dd_30d_20",
    "btc_dd_30d_30",
    "rv_spike_7d",
    "hy_widen_30d",
)

# ---------------------------------------------------------------------------
# Chronological splits. Declared before looking at test results.
# Published Emily history starts 2026-10-06. Reconstruction uses the HY OAS
# window that FRED currently serves.
# ---------------------------------------------------------------------------
PUBLISHED_DEV_END = date(2026, 11, 5)
PUBLISHED_TEST_START = date(2026, 11, 6)
PUBLISHED_TEST_END = date(2026, 12, 30)

RECON_DEV_START = date(2024, 2, 15)  # HY window + 45-day live lookback
RECON_DEV_END = date(2025, 6, 30)
RECON_TEST_START = date(2025, 7, 1)
RECON_TEST_END = date(2026, 12, 30)

# Purge: a development origin is scored only if its outcome window ends on or
# before the development end date. Test origins start on/after test start.

# ---------------------------------------------------------------------------
# Scores under test. Published values are used as stored. Never altered.
# ---------------------------------------------------------------------------
PUBLISHED_SCORES = (
    "vulnerability",
    "active",
    "forced_deleveraging_risk",
    "equity_rates_divergence",
)
PRIMARY_SCORE = "vulnerability"
ALARM_THRESHOLD = 45  # published Amber floor; not fit on outcomes
BUCKETS = (
    ("yellow_or_below", 0, 44),
    ("amber", 45, 59),
    ("orange", 60, 74),
    ("red", 75, 100),
)
# Published vulnerability in the live history occupies a narrow range. Terciles
# are computed on the development sample only and then frozen for the test set.

# ---------------------------------------------------------------------------
# Benchmarks. Windows declared here, not chosen on test scores.
# ---------------------------------------------------------------------------
TRAIL_VOL_DAYS = 30
TRAIL_DD_DAYS = 30
HY_CHANGE_OBS = 5
PERMUTATION_DRAWS = 1000
PERMUTATION_SEED = 20261231

# Probability mapping: univariate logistic fit on development origins only.
# score is mapped as score/100. No test-period refit.

# ---------------------------------------------------------------------------
# Uncertainty
# ---------------------------------------------------------------------------
BOOTSTRAP_DRAWS = 1000
BOOTSTRAP_BLOCK_DAYS = 14  # overlapping daily windows; block preserves local dependence
BOOTSTRAP_SEED = 20261231
WILSON_Z = 1.96
LEAD_LOOKBACK_DAYS = 14

# Live formula weights, copied from scripts/update_emily.py. Not re-estimated.
VULNERABILITY_WEIGHTS = {
    "Leverage and crowding": 23,
    "Momentum and sentiment": 14,
    "Crypto concentration": 13,
    "Cross-market transmission": 22,
    "Liquidity and absorption": 10,
    "Consumer exhaustion": 10,
    "Equity-rates divergence": 8,
}
ACTIVE_WEIGHTS = {
    "BTC price damage": 30,
    "Equity volatility": 20,
    "Credit synchronization": 20,
    "Cross-asset selling": 15,
    "Forced deleveraging": 10,
    "Stablecoin contraction": 5,
}
MIN_USABLE_WEIGHT = 60
