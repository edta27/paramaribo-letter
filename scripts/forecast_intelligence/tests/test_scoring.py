import math
import unittest

from forecast_intelligence import scoring


class ScoringTests(unittest.TestCase):
    def test_brier(self):
        self.assertAlmostEqual(scoring.brier(0.7, 1), 0.09)
        self.assertAlmostEqual(scoring.brier(0.7, 0), 0.49)
        with self.assertRaises(ValueError):
            scoring.brier(1.2, 1)
        with self.assertRaises(ValueError):
            scoring.brier(0.5, 2)

    def test_summary_and_skill(self):
        pairs = [(0.8, 1), (0.2, 0), (0.6, 1), (0.4, 0)]
        s = scoring.summarize_binary(pairs, reference=[0.5] * 4)
        self.assertAlmostEqual(s["brier"], (0.04 + 0.04 + 0.16 + 0.16) / 4)
        self.assertAlmostEqual(s["reference_brier"], 0.25)
        self.assertGreater(s["brier_skill"], 0)
        self.assertEqual(scoring.summarize_binary([])["n"], 0)

    def test_calibration_bins(self):
        bins = scoring.calibration_bins([(0.05, 0), (0.15, 1), (0.95, 1), (1.0, 1)])
        self.assertEqual(len(bins), 10)
        self.assertEqual(bins[0]["n"], 1)
        self.assertEqual(bins[9]["n"], 2)
        self.assertEqual(sum(b["n"] for b in bins), 4)
        self.assertIsNone(bins[5]["observed"])

    def test_no_calibration_claim_on_small_samples(self):
        st = scoring.calibration_status(2, 2)
        self.assertFalse(st["calibration_claim_allowed"])
        self.assertIn("Not established", st["statement"])
        self.assertFalse(scoring.calibration_status(500, 5)["calibration_claim_allowed"])
        self.assertFalse(scoring.calibration_status(60, 25, 20)["calibration_claim_allowed"])
        self.assertTrue(scoring.calibration_status(60, 25, 20)["sample_threshold_met"])

    def test_nonoverlapping_batches(self):
        rows = [{"batch_id": b, "window_start": a, "window_end": z} for b, a, z in [
            ("A", "2026-01-01", "2026-03-31"), ("B", "2026-01-08", "2026-04-07"),
            ("C", "2026-04-01", "2026-06-30"), ("D", "2026-04-01", "2026-06-30")]]
        self.assertEqual(scoring.nonoverlapping_batches(rows), 2)
        # Incomplete metadata invalidates the entire batch conservatively.
        self.assertEqual(scoring.nonoverlapping_batches(rows + [{"batch_id": "A"}]), 1)
        self.assertEqual(scoring.nonoverlapping_batches(rows + [{"batch_id": "E"}]), 2)

    def test_interval_and_range_errors(self):
        self.assertAlmostEqual(scoring.interval_score(90, 110, 100, 0.1), math.log(110) - math.log(90))
        self.assertGreater(scoring.interval_score(90, 110, 50, 0.1), scoring.interval_score(90, 110, 100, 0.1))
        q = {"0.05": 80, "0.25": 90, "0.5": 100, "0.75": 110, "0.95": 120}
        r = scoring.range_errors(q, 105)
        self.assertTrue(r["inside_50"])
        self.assertTrue(r["inside_90"])
        self.assertAlmostEqual(r["pct_error_median"], 5.0)
        self.assertFalse(scoring.range_errors(q, 130)["inside_90"])

    def test_timing_error(self):
        self.assertEqual(scoring.timing_error(20, None)["status"], "censored")
        self.assertEqual(scoring.timing_error(20, 25)["error_days"], 5)
        self.assertEqual(scoring.timing_error(None, 25)["status"], "no prediction")

    def test_block_skill_interval(self):
        rows = [{"origin": i, "reference_probability": .5, "p_ens": .8, "outcome": 1}
                for i in range(120)]
        self.assertFalse(scoring.block_skill_interval(rows[:20])["available"])
        result = scoring.block_skill_interval(rows)
        self.assertTrue(result["available"])
        for bound in result["brier_improvement_ci95"]:
            self.assertAlmostEqual(bound, .21)
        self.assertEqual(result, scoring.block_skill_interval(rows))

    def test_wilson(self):
        lo, hi = scoring.wilson(5, 10)
        self.assertLess(lo, 0.5)
        self.assertGreater(hi, 0.5)
        self.assertIsNone(scoring.wilson(0, 0))


if __name__ == "__main__":
    unittest.main()
