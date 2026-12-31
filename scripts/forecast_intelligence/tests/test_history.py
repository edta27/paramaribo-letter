import unittest
from datetime import date, timedelta

from forecast_intelligence import history
from forecast_intelligence.tests import fixtures as fx


class IndicatorTests(unittest.TestCase):
    def test_sma_rsi_macd(self):
        vals = [float(i) for i in range(1, 61)]
        self.assertEqual(history.sma(vals, 3)[2], 2.0)
        self.assertIsNone(history.sma(vals, 3)[1])
        self.assertEqual(history.rsi(vals, 14)[-1], 100.0)
        self.assertEqual(history.rsi(list(reversed(vals)), 14)[-1], 0.0)
        self.assertGreater(history.macd(vals)["line"], 0)

    def test_realized_vol(self):
        flat = [100.0] * 40
        self.assertEqual(history.realized_vol(flat, 30), 0.0)
        self.assertIsNone(history.realized_vol(flat, 50))


class CycleTests(unittest.TestCase):
    def setUp(self):
        self.series = fx.cycle_series()
        self.c = history.cycle_analysis(self.series)

    def test_completed_and_open_cycles(self):
        self.assertTrue(self.c["available"])
        self.assertEqual(self.c["stats"]["completed_cycles"], 4)
        self.assertTrue(self.c["cycles"][-1]["open"])
        self.assertTrue(all(not c["open"] for c in self.c["cycles"][:-1]))
        dd = self.c["stats"]["drawdown_pct"]
        self.assertLess(dd["deepest"], dd["shallowest"])

    def test_current_cycle_is_compared_not_forced(self):
        cur = self.c["current"]
        self.assertEqual(cur["timing_vs_history"], "beyond the longest completed peak-to-trough interval")
        self.assertEqual(cur["depth_vs_history"], "shallower than every completed cycle bear")
        self.assertTrue(all(w["passed"] for w in cur["analog_timing_windows"]))

    def test_relief_rallies(self):
        d0 = date(2020, 1, 1)
        path = [100, 80, 60, 75, 80, 60, 50, 40, 52, 30]
        seg = [(d0 + timedelta(days=i * 10), float(p)) for i, p in enumerate(path)]
        rallies = history.relief_rallies(seg, 0.2)
        self.assertEqual(len(rallies), 2)
        self.assertAlmostEqual(rallies[0]["gain"], 80 / 60 - 1)
        self.assertAlmostEqual(rallies[1]["gain"], 52 / 40 - 1)

    def test_short_history_is_unavailable(self):
        self.assertFalse(history.cycle_analysis(self.series[:100])["available"])
        self.assertFalse(history.technical_state(self.series[:100])["available"])


class CrossAssetTests(unittest.TestCase):
    def test_crisis_windows_only_use_covered_series(self):
        btc = fx.random_walk(date(2019, 1, 1), 2500, 5000, 0.03, 1)
        out = {w["id"]: w for w in history.crisis_windows({"btc": btc, "sp500": []})}
        self.assertIsNotNone(out["covid-2020"]["moves"]["btc"])
        self.assertIsNone(out["covid-2020"]["moves"]["sp500"])
        self.assertLessEqual(out["covid-2020"]["moves"]["btc"]["max_drawdown_pct"], 0)

    def test_correlation_requires_overlap(self):
        btc = fx.random_walk(date(2024, 1, 1), 200, 100, 0.03, 1)
        same = [(d, p * 2) for d, p in btc]
        rows = history.cross_asset_correlations(btc, {"x": {"series": same, "label": "x"}, "empty": {"series": []}})
        self.assertAlmostEqual(rows[0]["corr_90"], 1.0, places=6)
        self.assertIsNone(rows[1]["corr_90"])

    def test_volume_divergence(self):
        p = fx.random_walk(date(2025, 1, 1), 120, 100, 0.02, 3)
        v = [(d, 1e9) for d, _ in p]
        self.assertTrue(history.volume_divergence(p, v)["available"])
        self.assertFalse(history.volume_divergence(p[:50], v)["available"])


if __name__ == "__main__":
    unittest.main()
