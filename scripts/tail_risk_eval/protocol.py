"""Pre-registered evaluation protocol for Controller tail-risk forecasts.

Every constant in this module was fixed on 2026-12-31 before any held-out test
score was computed. Do not edit these values to improve retrospective results.
The live Controller, Forecast Intelligence issuance, Challenger controls, and
ledger records are out of scope and must not be changed by this evaluation.
"""

from __future__ import annotations

from datetime import date

PROTOCOL_ID = "controller-tail-risk-oos-2026-12-31"
PROTOCOL_FROZEN_ON = date(2026, 12, 31)
PROTOCOL_NOTE = (
    "Frozen before test-period scoring. Development scores may be inspected. "
    "Held-out test scores are computed once with these parameters and reported as-is."
)

# ---------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------
PRIMARY_VENUE = "coinbase"
BTC_PRODUCT = "BTC-USD"
PENGU_PRODUCT = "PENGU-USD"
BACKUP_VENUES = ("okx", "bitstamp")
OHLC_GRANULARITY_SECONDS = 86400
LAST_COMPLETE_UTC_DAY = date(2026, 12, 30)  # evaluation date is 2026-12-31; exclude the incomplete day
FIXTURE_DIR_NAME = "2026-12-31"
# Data-quality screen, added 2026-12-31 after development diagnostics found one
# Coinbase BTC-USD bad tick (2017-04-15 low 0.06 vs Bitstamp low 1165). This is
# not a model parameter and was not chosen to improve test scores. A bar is
# unusable if its low is below 5% of the session body. The 10 Oct 2025 PENGU
# wick remains usable under this rule.
BAD_TICK_LOW_FRACTION = 0.05

# ---------------------------------------------------------------------------
# Chronological split. Declared before looking at test results.
# BTC holdout_start matches the existing FI walk-forward holdout (2022-01-01).
# PENGU listed later; 2026 is the held-out year. The published 48-week audit
# already examined 2026 weekly lows, so PENGU 2026 is chronological OOS for
# these frozen rules but is not a virgin sample relative to that audit.
# ---------------------------------------------------------------------------
BTC_WARMUP_END = date(2015, 12, 31)
BTC_DEV_START = date(2016, 1, 1)
BTC_DEV_END = date(2021, 12, 31)
BTC_TEST_START = date(2022, 1, 1)
BTC_TEST_END = date(2026, 12, 30)

# Coinbase PENGU-USD fixture starts 2025-02-13. First Monday with 90 prior daily
# bars is 2025-05-19. This date was set from listing coverage, before any score.
PENGU_DEV_START = date(2025, 5, 19)
PENGU_DEV_END = date(2025, 12, 31)
PENGU_TEST_START = date(2026, 1, 1)
PENGU_TEST_END = date(2026, 12, 30)

# Purge rule: a development origin is scored only if its outcome window ends
# on or before the development end date. Test origins start on/after test start.

# ---------------------------------------------------------------------------
# Forecast origin and outcome windows
# ---------------------------------------------------------------------------
ORIGIN_WEEKDAY = 0  # Monday UTC
WEEKLY_HORIZON_DAYS = 7  # lows/closes on origin+1 .. origin+7
CONTROLLER_HORIZONS = (30, 90)
MIN_HISTORY_DAYS = 90
FHS_MIN_WINDOWS_BTC = 200
FHS_MIN_WINDOWS_PENGU = 120
FHS_WARMUP = 30
EWMA_LAMBDA = 0.94  # same as live FI-FHS-1; not re-estimated
BLEND = ((30, 0.5), (90, 0.3), (365, 0.2))  # live FI-LN-1; not re-estimated
AUDIT_VOL_WINDOW = 90  # published 48-week audit volatility model
AUDIT_GAP_DAYS = 1  # audit: Monday close, Tuesday gap, then 7-day window
AUDIT_WINDOW_DAYS = 7

# ---------------------------------------------------------------------------
# Pre-registered metrics
# ---------------------------------------------------------------------------
WEEKLY_LOW_QUANTILES = (0.05, 0.10, 0.20, 0.50)
PINBALL_QUANTILES = (0.05, 0.10, 0.20, 0.50)
TAIL_DROP_THRESHOLDS = (0.10, 0.20, 0.30)  # weekly low vs origin close
COVERAGE_NOMINAL = {0.05: 0.95, 0.10: 0.90, 0.20: 0.80, 0.50: 0.50}
# Coverage of quantile q: share of weeks whose realized weekly low is >= the
# predicted q-quantile of the weekly-low distribution. Nominal = 1 - q.

# ---------------------------------------------------------------------------
# Benchmarks. Windows and N values are declared here, not chosen on test scores.
# ---------------------------------------------------------------------------
HS_WINDOWS = (90, 180, 365)
EWMA_NORMAL_LABEL = "ewma_normal"
STUDENT_T_DF_FIXED = 5.0  # pre-declared; not fitted on the test period
STUDENT_T_TRAILING = 365
STUDENT_T_PATHS = 2000  # Monte Carlo paths for weekly-min quantiles; frozen computational budget
NAIVE_WORST_WEEKS = (4, 12)
VOL_SCALE_FLOOR = 1e-8

# ---------------------------------------------------------------------------
# Uncertainty
# ---------------------------------------------------------------------------
BOOTSTRAP_DRAWS = 1000
BOOTSTRAP_BLOCK_WEEKS = 8  # overlapping weekly windows; block preserves local dependence
BOOTSTRAP_SEED = 20261231
WILSON_Z = 1.96
NONOVERLAP_STEP_WEEKS = 1  # weekly origins already; robustness uses every 1st vs stride 2?

# Methods under test. Live FI names are evaluation reconstructions of published
# rules; they are not a change to issuance.
AUDIT_METHODS = (
    "audit_gbm90_median",
    "audit_gbm90_q20",
    "audit_prior_7d_low",
    "audit_median_12w_decline",
)
CONTROLLER_METHODS = (
    "fi_ln_blend",
    "fi_fhs",
    "fi_ensemble",
)
BENCHMARK_METHODS = (
    "hs_90",
    "hs_180",
    "hs_365",
    "ewma_normal",
    "student_t_df5",
    "naive_worst_4w",
    "naive_worst_12w",
)

DIAGNOSIS_HYPOTHESES = (
    "median_point_forecast_is_not_a_tail_forecast",
    "normal_gbm_understates_fat_tails",
    "volatility_window_lags_regime_shift",
    "clipping_or_floors",
    "pengu_limited_history",
    "lookahead_in_rule_selection",
    "intraday_low_vs_close_mismatch",
    "live_ln_ranges_too_narrow",
)
