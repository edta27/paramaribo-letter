import math
import unittest
from datetime import date

from forecast_intelligence import forecast
from forecast_intelligence.common import norm_cdf, norm_ppf, percentile
from forecast_intelligence.tests import fixtures as fx

SERIES = fx.random_walk(date(2012, 1, 1), 3000, 100.0, 0.035, seed=11)


class MathTests(unittest.TestCase):
    def test_normal_inverse(self):
        for p in (0.001, 0.025, 0.3, 0.5, 0.8, 0.999):
            self.assertAlmostEqual(norm_cdf(norm_ppf(p)), p, places=7)

    def test_percentile(self):
        self.assertEqual(percentile([1, 2, 3, 4], 0.5), 2.5)
        self.assertIsNone(percentile([], 0.5))


class LognormalTests(unittest.TestCase):
    def test_touch_probability_properties(self):
        pm = forecast.PriceModels
        p = [pm.ln_touch(100, lvl, 0.03, 30) for lvl in (95, 90, 80, 70)]
        self.assertTrue(all(0 <= x <= 1 for x in p))
        self.assertEqual(p, sorted(p, reverse=True))  # farther level, lower probability
        self.assertLess(pm.ln_touch(100, 80, 0.03, 30), pm.ln_touch(100, 80, 0.03, 90))  # longer window, higher probability
        self.assertLess(pm.ln_touch(100, 80, 0.02, 30), pm.ln_touch(100, 80, 0.04, 30))  # higher vol, higher probability
        self.assertGreater(pm.ln_touch(100, 120, 0.03, 30), 0)
        # Symmetric in log space before the monitoring correction.
        self.assertAlmostEqual(pm.ln_touch(100, 80, 1e-9 + 0.03, 30), pm.ln_touch(100, 125, 0.03, 30), delta=0.06)

    def test_quantiles_and_first_passage(self):
        pm = forecast.PriceModels
        qs = [pm.ln_quantile(100, 0.03, 30, q) for q in forecast.QUANTILES]
        self.assertEqual(qs, sorted(qs))
        self.assertAlmostEqual(pm.ln_quantile(100, 0.03, 30, 0.5), 100)
        fp = pm.ln_first_passage(100, 80, 0.03, 90)
        self.assertAlmostEqual(fp["probability"], pm.ln_touch(100, 80, 0.03, 90), places=9)
        self.assertLessEqual(fp["q25_days"], fp["median_days"])
        self.assertLessEqual(fp["median_days"], fp["q75_days"])
        self.assertLessEqual(fp["q75_days"], 90)


class FHSAndLeakageTests(unittest.TestCase):
    def test_fhs_is_drift_neutral_by_mirroring(self):
        trend = fx.random_walk(date(2012, 1, 1), 2500, 100.0, 0.03, seed=5, drift=0.004)
        pm = forecast.PriceModels(trend)
        t = pm.n - 1
        q = pm.fhs_quantiles(t, 30, (0.25, 0.5, 0.75))
        self.assertAlmostEqual(q[0.5], pm.prices[t], delta=pm.prices[t] * 1e-9)
        self.assertAlmostEqual(math.log(q[0.75] / pm.prices[t]), -math.log(q[0.25] / pm.prices[t]), places=9)

    def test_no_lookahead(self):
        """Forecasts at origin t must not change when later prices change."""
        a = forecast.forecast_asset(SERIES[:2000], "BTC")
        altered = SERIES[:2000] + [(d, p * 0.2) for d, p in SERIES[2000:]]
        b_full = forecast.PriceModels(altered)
        t = 1999
        b_sigma = b_full.blended_sigma(t)
        self.assertAlmostEqual(a["sigma_daily_blended"], b_sigma, places=12)
        for e in a["events"]:
            p_fhs, _ = b_full.fhs_touch(t, e["horizon_days"], e["level"])
            self.assertAlmostEqual(e["p_fhs"], p_fhs, places=12, msg=e["event_key"])

    def test_walk_forward_no_leakage(self):
        base = forecast.walk_forward(SERIES, start=date(2015, 1, 1), step=30, fhs_start=date(2012, 2, 1), min_fhs_windows=50)
        cut = 2200
        altered = SERIES[:cut] + [(d, p * 3.0) for d, p in SERIES[cut:]]
        alt = forecast.walk_forward(altered, start=date(2015, 1, 1), step=30, fhs_start=date(2012, 2, 1), min_fhs_windows=50)
        cut_day = SERIES[cut][0]
        for r1, r2 in zip(base["rows"], alt["rows"]):
            if r1["origin"] < cut_day:
                self.assertAlmostEqual(r1["p_ln"], r2["p_ln"], places=12)
                self.assertEqual(r1["p_fhs"], r2["p_fhs"])

    def test_live_forecast_consistency(self):
        f = forecast.forecast_asset(SERIES, "BTC", fhs_start=date(2012, 2, 1))
        self.assertTrue(f["available"])
        for e in f["events"]:
            self.assertTrue(0 <= e["probability"] <= 1)
            self.assertTrue(0 <= e["reference_probability"] <= 1)
        for direction in ("below", "above"):
            for h in forecast.HORIZONS:
                ps = [e["probability"] for e in sorted((e for e in f["events"] if e["direction"] == direction and e["horizon_days"] == h),
                                                       key=lambda e: abs(e["level_ratio"] - 1))]
                self.assertEqual(ps, sorted(ps, reverse=True))
        by = {(e["direction"], e["level_ratio"], e["horizon_days"]): e["probability"] for e in f["events"]}
        for (d, r, h), p in by.items():
            if h == 90:
                self.assertGreaterEqual(p, by[(d, r, 30)])
        masses = sum(s["model_mass"] for s in f["scenarios"])
        self.assertAlmostEqual(masses, 1.0)
        for h in ("30", "90"):
            q = f["ranges"][h]["ensemble"]
            vals = [q[k] for k in sorted(q, key=float)]
            self.assertEqual(vals, sorted(vals))
        for s in f["scenarios"]:
            if s["low"] is not None:
                self.assertLess(s["low"], s["high"])

    def test_monotonic_enforcement_records_adjustments(self):
        events = [
            {"event_key": "a", "direction": "below", "level_ratio": 0.9, "horizon_days": 30, "p": 0.2},
            {"event_key": "b", "direction": "below", "level_ratio": 0.8, "horizon_days": 30, "p": 0.3},
            {"event_key": "c", "direction": "below", "level_ratio": 0.9, "horizon_days": 90, "p": 0.1},
        ]
        notes = forecast.enforce_monotonic(events, "p")
        self.assertEqual(events[1]["p"], 0.2)
        self.assertEqual(events[2]["p"], 0.2)
        self.assertEqual(len(notes), 2)

    def test_insufficient_history(self):
        self.assertFalse(forecast.forecast_asset(SERIES[:100], "BTC")["available"])
        self.assertFalse(forecast.walk_forward(SERIES[:500])["available"])


if __name__ == "__main__":
    unittest.main()
