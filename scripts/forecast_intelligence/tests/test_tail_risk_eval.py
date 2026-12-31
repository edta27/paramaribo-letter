"""Tests for the evaluation-only tail-risk harness. No network access."""

from __future__ import annotations

import math
import unittest
from datetime import date, timedelta
from pathlib import Path

from tail_risk_eval.data import FIXTURE_ROOT, load_manifest, load_ohlc, load_primary_series
from tail_risk_eval.evaluate import segment_for, weekly_outcome
from tail_risk_eval.models import ewma_vol_path, forecast_origin, realized_vol
from tail_risk_eval.protocol import (
    BTC_TEST_START,
    PENGU_TEST_START,
    PROTOCOL_FROZEN_ON,
    PROTOCOL_ID,
    WEEKLY_LOW_QUANTILES,
)
from tail_risk_eval.models import fi_fhs_low_quantiles
from tail_risk_eval.stats import (
    gbm_min_quantile,
    pinball,
    student_t_cdf,
    student_t_ppf,
    wilson_interval,
    zero_price_growth_drift,
)
from forecast_intelligence.forecast import PriceModels


def _synth_rows(start: date, n: int, p0: float = 100.0) -> list[dict]:
    rows = []
    price = p0
    for i in range(n):
        day = start + timedelta(days=i)
        shock = 0.01 * math.sin(i / 5.0) - (0.08 if i % 47 == 0 and i else 0.0)
        open_ = price
        close = price * math.exp(shock)
        high = max(open_, close) * 1.01
        low = min(open_, close) * 0.99
        rows.append({"date": day, "open": open_, "high": high, "low": low, "close": close, "volume": 1.0})
        price = close
    return rows


class ProtocolTests(unittest.TestCase):
    def test_protocol_is_frozen_and_split_declared(self):
        self.assertEqual(PROTOCOL_ID, "controller-tail-risk-oos-2026-12-31")
        self.assertEqual(PROTOCOL_FROZEN_ON, date(2026, 12, 31))
        self.assertEqual(BTC_TEST_START, date(2022, 1, 1))
        self.assertEqual(PENGU_TEST_START, date(2026, 1, 1))
        self.assertEqual(WEEKLY_LOW_QUANTILES, (0.05, 0.10, 0.20, 0.50))

    def test_development_window_cannot_cross_holdout(self):
        self.assertEqual(segment_for("BTC", date(2021, 12, 20), date(2021, 12, 27)), "development")
        self.assertIsNone(segment_for("BTC", date(2021, 12, 27), date(2022, 1, 3)))
        self.assertEqual(segment_for("BTC", date(2022, 1, 3), date(2022, 1, 10)), "test")
        self.assertIsNone(segment_for("PENGU", date(2025, 12, 29), date(2026, 1, 5)))
        self.assertEqual(segment_for("PENGU", date(2026, 1, 5), date(2026, 1, 12)), "test")


class FixtureTests(unittest.TestCase):
    def test_dated_fixtures_exist_and_do_not_include_incomplete_day(self):
        manifest = load_manifest()
        self.assertEqual(manifest["primary_venue"], "coinbase")
        self.assertEqual(manifest["failures"], [])
        series = load_primary_series()
        self.assertGreater(len(series["BTC"]), 4000)
        self.assertGreater(len(series["PENGU"]), 600)
        self.assertEqual(series["BTC"][-1]["date"], date(2026, 12, 30))
        self.assertEqual(series["PENGU"][0]["date"], date(2025, 2, 13))
        self.assertTrue((FIXTURE_ROOT / "btc-usd-coinbase.csv").exists())
        bad = [r for r in series["BTC"] if r.get("bad_tick")]
        self.assertEqual([r["date"] for r in bad], [date(2017, 4, 15)])
        self.assertFalse(any(r.get("bad_tick") for r in series["PENGU"]))

    def test_ohlc_loader_rejects_nothing_on_primary_files(self):
        rows = load_ohlc(FIXTURE_ROOT / "pengu-usd-coinbase.csv")
        self.assertTrue(all(r["low"] <= r["close"] <= r["high"] for r in rows))


class MetricTests(unittest.TestCase):
    def test_pinball_and_wilson(self):
        self.assertAlmostEqual(pinball(1.0, 1.0, 0.2), 0.0)
        self.assertGreater(pinball(0.5, 1.0, 0.2), pinball(0.9, 1.0, 0.2))
        lo, hi = wilson_interval(5, 10)
        self.assertLess(lo, 0.5)
        self.assertGreater(hi, 0.5)

    def test_student_t_cdf_roundtrip(self):
        for p in (0.05, 0.2, 0.5, 0.8):
            x = student_t_ppf(p, 5.0)
            self.assertAlmostEqual(student_t_cdf(x, 5.0), p, places=4)

    def test_gbm_median_low_is_below_spot(self):
        q50 = gbm_min_quantile(100.0, 0.03, 7, 0.50)
        q20 = gbm_min_quantile(100.0, 0.03, 7, 0.20)
        self.assertLess(q20, q50)
        self.assertLess(q50, 100.0)

    def test_zero_price_growth_lowers_the_audit_minimum(self):
        sigma = 0.06
        mu = zero_price_growth_drift(sigma)
        drifted = gbm_min_quantile(100.0, sigma, 8, 0.50, mu=mu)
        zero_log = gbm_min_quantile(100.0, sigma, 8, 0.50, mu=0.0)
        self.assertLess(drifted, zero_log)

    def test_published_pengu_week_matches_zero_price_growth(self):
        # Coinbase Monday 2026-01-05 close and 90-day sigma reconstruct the published
        # 2026-01-07 audit levels only under zero expected price growth and an 8-day window.
        rows = load_ohlc(FIXTURE_ROOT / "pengu-usd-coinbase.csv")
        by_date = {r["date"]: i for i, r in enumerate(rows)}
        t = by_date[date(2026, 1, 5)]
        closes = [r["close"] for r in rows]
        from tail_risk_eval.models import realized_vol
        sigma = realized_vol(closes, t, 90)
        mu = zero_price_growth_drift(sigma)
        q20 = gbm_min_quantile(rows[t]["close"], sigma, 8, 0.20, mu=mu)
        self.assertAlmostEqual(q20, 0.010110, places=5)


class LeakageTests(unittest.TestCase):
    def test_forecast_origin_ignores_future_prices(self):
        rows = _synth_rows(date(2020, 1, 6), 220)  # Monday start
        t = 147  # 21 weeks later, still Monday
        self.assertEqual(rows[t]["date"].weekday(), 0)
        base = forecast_origin(rows, t, "BTC", PriceModels([(r["date"], r["close"]) for r in rows[: t + 1]]),
                               ewma_vol_path([r["close"] for r in rows[: t + 1]]), use_lows=True)
        altered = [dict(r) for r in rows]
        for i in range(t + 1, len(altered)):
            altered[i]["close"] *= 0.2
            altered[i]["low"] *= 0.2
            altered[i]["high"] *= 0.2
            altered[i]["open"] *= 0.2
        alt = forecast_origin(altered, t, "BTC", PriceModels([(r["date"], r["close"]) for r in altered[: t + 1]]),
                              ewma_vol_path([r["close"] for r in altered[: t + 1]]), use_lows=True)
        self.assertAlmostEqual(base["sigma90"], alt["sigma90"], places=12)
        self.assertEqual(base["methods"]["hs_90"]["quantiles"], alt["methods"]["hs_90"]["quantiles"])
        self.assertEqual(base["methods"]["audit_gbm90"]["quantiles"], alt["methods"]["audit_gbm90"]["quantiles"])

    def test_weekly_outcome_uses_only_future_window(self):
        rows = _synth_rows(date(2020, 1, 6), 40)
        t = 14
        out = weekly_outcome(rows, t, use_lows=True)
        self.assertEqual(out["window_end"], rows[t]["date"] + timedelta(days=7))
        expected = min(r["low"] for r in rows[t + 1:t + 8])
        self.assertEqual(out["weekly_low"], expected)

    def test_fhs_weekly_low_pool_includes_mirrored_maxima(self):
        rows = _synth_rows(date(2020, 1, 6), 260)
        series = [(r["date"], r["close"]) for r in rows]
        pm = PriceModels(series)
        t = 210
        qs = fi_fhs_low_quantiles(pm, t, (0.05, 0.50), "PENGU")
        self.assertIsNotNone(qs)
        self.assertLess(qs[0.05], qs[0.50])
        # A mirrored pool is symmetric around zero in log space, so the median weekly
        # minimum cannot sit above spot.
        self.assertLessEqual(qs[0.50], rows[t]["close"] * (1.0 + 1e-12))

    def test_realized_vol_uses_only_past_closes(self):
        rows = _synth_rows(date(2020, 1, 6), 120)
        closes = [r["close"] for r in rows]
        v1 = realized_vol(closes, 100, 90)
        closes2 = closes[:]
        closes2[101] *= 0.5
        v2 = realized_vol(closes2, 100, 90)
        self.assertAlmostEqual(v1, v2, places=12)


class LiveCodeUntouchedTests(unittest.TestCase):
    def test_eval_package_does_not_import_controller_issuance(self):
        root = Path(__file__).resolve().parents[2] / "tail_risk_eval"
        banned = ("controller", "ledger", "challenger")
        for path in root.glob("*.py"):
            text = path.read_text(encoding="utf-8")
            for name in banned:
                self.assertNotIn(f"forecast_intelligence.{name}", text)
                self.assertNotIn(f"from forecast_intelligence import {name}", text)
