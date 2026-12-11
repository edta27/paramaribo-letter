import json
import math
import unittest
from datetime import date, datetime, timedelta, timezone

from forecast_intelligence import crypto_stress as cs
from forecast_intelligence.common import ASSETS_PATH
from forecast_intelligence.tests import fixtures as fx

NOW = datetime(2026, 12, 11, 15, tzinfo=timezone.utc)
BTC = fx.random_walk(date(2025, 1, 1), 700, 90000, 0.03, 21)
rng_alt = fx.random_walk(date(2025, 1, 1), 700, 1.0, 0.03, 22)
ALT = [(d, 0.01 * math.exp(1.8 * math.log(b / BTC[0][1])) * e) for (d, b), (_, e) in zip(BTC, rng_alt)]


class VestingTests(unittest.TestCase):
    def test_linear_vesting(self):
        c, e = date(2025, 12, 17), date(2028, 12, 17)
        self.assertEqual(cs.vested(300, c, e, date(2025, 1, 1)), 0)
        self.assertEqual(cs.vested(300, c, e, date(2029, 1, 1)), 300)
        mid = c + (e - c) / 2
        self.assertAlmostEqual(cs.vested(300, c, e, mid), 150, delta=0.2)

    def test_registry_schedule_projection(self):
        tok = json.loads(ASSETS_PATH.read_text())["assets"]["PENGU"]["tokenomics"]
        proj = cs.unlock_projection(tok, date(2026, 12, 11))
        total_alloc = sum(r["allocation"] for r in proj["schedule"])
        self.assertAlmostEqual(total_alloc, 88888888888 * (0.178 + 0.1148), delta=1)
        daily = proj["total"]["next_30d"] / 30
        self.assertAlmostEqual(daily / 1e6, 23.75, delta=0.2)  # DefiLlama shows ~23.75M PENGU/day


class StressTests(unittest.TestCase):
    def setUp(self):
        self.params = cs.stress_params(ALT, BTC)

    def test_params_and_beta_range(self):
        self.assertTrue(self.params["available"])
        lo, mid, hi = self.params["beta_down"]
        self.assertLessEqual(lo, mid)
        self.assertLessEqual(mid, hi)
        self.assertGreater(mid, 1.0)

    def test_ranges_are_ordered_and_monotone(self):
        x0, b0 = ALT[-1][1], BTC[-1][1]
        prev_hi = None
        for level in (b0 * 1.2, b0, b0 * 0.7, b0 * 0.4):
            lo, hi = cs.stress_range(self.params, x0, b0, level, "normal")
            self.assertLess(lo, hi)
            if prev_hi is not None:
                self.assertLess(hi, prev_hi)
            prev_hi = hi
        normal = cs.stress_range(self.params, x0, b0, b0 * 0.7, "normal")
        crisis = cs.stress_range(self.params, x0, b0, b0 * 0.7, "crisis")
        self.assertLess(crisis[1], normal[1])
        self.assertLess(crisis[0], normal[0])

    def test_matrix_is_conditional_without_probabilities_in_cells(self):
        m = cs.stress_matrix(self.params, ALT[-1][1], BTC[-1][1], [46000], lambda lvl: 0.3)
        self.assertEqual(m["kind"], "conditional_ranges_not_probabilities")
        self.assertIn(46000.0, [r["btc_level"] for r in m["rows"]])
        for row in m["rows"]:
            for cell in row["cells"].values():
                self.assertEqual(set(cell), {"low", "high"})
            if "btc_reach_probability_90d" in row:
                self.assertIn("unconditional", row["btc_reach_probability_kind"])

    def test_short_history_is_unavailable(self):
        self.assertFalse(cs.stress_params(ALT[:60], BTC)["available"])


class ValuationTests(unittest.TestCase):
    def test_missing_inputs_are_declared(self):
        cfg = json.loads(ASSETS_PATH.read_text())["assets"]["PENGU"]
        v = cs.valuation(cfg, None, [], BTC, None, None, [], date(2026, 12, 11))
        self.assertIsNone(v["market_cap"])
        for k in ("order_book_depth", "holder_concentration", "exchange_reserves", "ecosystem_revenue"):
            self.assertIn(k, v["unavailable"])

    def test_market_numbers(self):
        cfg = json.loads(ASSETS_PATH.read_text())["assets"]["PENGU"]
        m = {"current_price": 0.01, "circulating_supply": 6e10, "total_supply": 8e10, "max_supply": 8.8888888888e10,
             "market_cap": 6e8, "total_volume": 6e7}
        v = cs.valuation(cfg, m, ALT, BTC, {"bid_depth_2pct_usd": 1e6}, {"top20_share": 0.6}, [], date(2026, 12, 11))
        self.assertAlmostEqual(v["market_cap"], 6e8)
        self.assertAlmostEqual(v["mcap_to_fdv"], 6e8 / (0.01 * 8.8888888888e10))
        self.assertAlmostEqual(v["volume_to_mcap"], 0.1)
        self.assertIn("unlock_value_next_90d", v)
        self.assertNotIn("supply_conflict", v)


class HypothesisTests(unittest.TestCase):
    def test_statuses(self):
        hyps = json.loads(fx.Path(ASSETS_PATH.parent / "prior-hypotheses.json").read_text())["hypotheses"]
        pengu = [(date(2026, 9, 1) + timedelta(days=i), 0.004) for i in range(100)]
        out = {h["id"]: h for h in cs.evaluate_hypotheses(hyps, {"PENGU": pengu}, {"BTC": 46800, "PENGU": 0.003}, NOW,
                                                         lambda a, l, d: {"probability": 0.1})}
        cond = out["PENGU-H-2026-09-02A"]
        self.assertEqual(cond["status"], "condition met")
        self.assertEqual(cond["observed_vs_ranges"]["most_likely"], "inside")
        self.assertEqual(out["PENGU-H-2026-09-11A"]["status"], "open")
        self.assertIn("not validated", out["PENGU-H-2026-12-11-SPEC"]["status"])
        hit = [(date(2026, 10, 1), 0.0015)]
        out2 = {h["id"]: h for h in cs.evaluate_hypotheses(hyps, {"PENGU": hit}, {"BTC": 90000, "PENGU": 0.003}, NOW)}
        self.assertEqual(out2["PENGU-H-2026-09-11A"]["status"], "met on a daily close")
        self.assertEqual(out2["PENGU-H-2026-09-02A"]["status"], "condition not met")


if __name__ == "__main__":
    unittest.main()
