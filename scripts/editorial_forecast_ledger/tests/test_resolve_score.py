import math
import unittest
from datetime import datetime, timezone

from editorial_forecast_ledger.resolve import resolve_forecast
from editorial_forecast_ledger.scoring import brier_mece, log_score, score_forecast, summarize
from editorial_forecast_ledger.tests.fixtures import AFTER, binary_forecast, mece_forecast, week_prices


class ResolveScoreTests(unittest.TestCase):
    def test_pending_before_horizon_end(self):
        now = datetime(2027, 1, 3, 0, 0, tzinfo=timezone.utc)
        result = resolve_forecast(mece_forecast(), week_prices([95] * 7), now)
        self.assertEqual(result["status"], "pending")
        self.assertFalse(result["counted_as_correct"])
        self.assertNotIn("scores", result)

    def test_unscorable_legacy_shape_is_not_resolved_as_correct(self):
        forecast = mece_forecast()
        del forecast["horizon"]
        # Resolver expects a horizon; missing horizon is unscorable.
        forecast["horizon"] = {}
        result = resolve_forecast(forecast, week_prices([95] * 7), AFTER)
        self.assertEqual(result["status"], "unscorable")
        self.assertFalse(result["counted_as_correct"])

    def test_mece_resolution_and_scores(self):
        # Closes stay between 90 and 100: outcome D at 55%.
        result = resolve_forecast(mece_forecast(), week_prices([95, 96, 97, 94, 93, 98, 99]), AFTER)
        self.assertEqual(result["status"], "resolved")
        self.assertEqual(result["outcome_id"], "D")
        scores = result["scores"]
        expected_brier = (0.10 - 0) ** 2 + (0.20 - 0) ** 2 + (0.15 - 0) ** 2 + (0.55 - 1) ** 2
        self.assertAlmostEqual(scores["brier_multicategory"], expected_brier)
        self.assertAlmostEqual(scores["log_score"], math.log(0.55))
        self.assertAlmostEqual(scores["baseline_uniform"]["brier_multicategory"], brier_mece(
            {"A": 0.25, "B": 0.25, "C": 0.25, "D": 0.25}, "D"))
        self.assertFalse(result["counted_as_correct"])

    def test_mece_upper_path(self):
        result = resolve_forecast(mece_forecast(), week_prices([95, 111, 96, 94, 93, 98, 99]), AFTER)
        self.assertEqual(result["outcome_id"], "A")
        self.assertAlmostEqual(result["scores"]["log_score"], math.log(0.10))

    def test_binary_brier_and_log(self):
        result = resolve_forecast(binary_forecast(), week_prices([101, 99, 98, 97, 96, 95, 94]), AFTER)
        self.assertEqual(result["outcome_id"], "yes")
        self.assertAlmostEqual(result["scores"]["brier_binary_first_outcome"], (0.30 - 1) ** 2)
        self.assertAlmostEqual(result["scores"]["log_score"], log_score(0.30))

    def test_pending_and_unscorable_excluded_from_summary(self):
        resolved = resolve_forecast(mece_forecast(), week_prices([95] * 7), AFTER)
        rows = [
            {"status": "resolved", "scores": resolved["scores"]},
            {"status": "pending"},
            {"status": "unscorable"},
            {"status": "legacy_unscorable"},
        ]
        summary = summarize(rows)
        self.assertEqual(summary["n_resolved"], 1)
        self.assertEqual(summary["n_pending"], 1)
        self.assertEqual(summary["n_unscorable"], 2)
        self.assertAlmostEqual(summary["brier_multicategory"], resolved["scores"]["brier_multicategory"])

    def test_score_forecast_helper_matches_manual_mece(self):
        scores = score_forecast(mece_forecast(), "B")
        self.assertAlmostEqual(scores["assigned_probability"], 0.20)
        self.assertEqual(scores["baseline_climatology"]["kind"], "uniform_fallback")

    def test_downside_intraday_touch_uses_the_low(self):
        forecast = binary_forecast()
        forecast["outcomes"][0]["event"] = {
            "source": "coinbase", "product": "BTC-USD",
            "reference_price_type": "intraday_touch",
            "threshold": 90, "comparison": "lt", "window": "any_in_horizon",
        }
        forecast["outcomes"][1]["event"] = {
            "source": "coinbase", "product": "BTC-USD",
            "reference_price_type": "utc_daily_low",
            "threshold": 90, "comparison": "gte", "window": "all_in_horizon",
        }
        prices = week_prices([95] * 7)
        prices["closes"][2]["low"] = 89.0
        prices["closes"][2]["high"] = 96.0
        result = resolve_forecast(forecast, prices, AFTER)
        self.assertEqual(result["status"], "resolved")
        self.assertEqual(result["outcome_id"], "yes")

    def test_mismatched_price_source_is_unscorable(self):
        prices = week_prices([95] * 7)
        prices["source"] = "bitstamp"
        result = resolve_forecast(mece_forecast(), prices, AFTER)
        self.assertEqual(result["status"], "pending")
        self.assertIn("does not match", result["reason"])
        self.assertFalse(result["counted_as_correct"])
        good = resolve_forecast(mece_forecast(), week_prices([95] * 7), AFTER)
        self.assertEqual(good["status"], "resolved")
