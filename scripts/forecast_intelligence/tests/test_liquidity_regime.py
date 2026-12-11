import unittest
from datetime import date, datetime, timedelta, timezone

from forecast_intelligence import liquidity, regime

NOW = datetime(2026, 12, 11, 15, 0, tzinfo=timezone.utc)


def daily(n, start_value, step):
    d0 = date(2025, 6, 1)
    return [(d0 + timedelta(days=i), start_value + step * i) for i in range(n)]


class LiquidityTests(unittest.TestCase):
    def test_net_liquidity(self):
        walcl = [(date(2026, 1, 7), 7000.0), (date(2026, 1, 14), 6990.0)]
        tga = [(date(2026, 1, 7), 800.0), (date(2026, 1, 14), 820.0)]
        rrp = [(date(2026, 1, 6), 100.0), (date(2026, 1, 13), 90.0)]
        self.assertEqual(liquidity.net_liquidity(walcl, tga, rrp), [(date(2026, 1, 7), 6100.0), (date(2026, 1, 14), 6080.0)])

    def test_composite_withholds_low_coverage(self):
        c = liquidity.composite("x", [("a", 0.5, 30, ""), ("b", None, 70, "missing")])
        self.assertIsNone(c["score"])
        self.assertIn("below", c["withheld_reason"])
        c = liquidity.composite("x", [("a", 1.0, 60, ""), ("b", None, 40, "missing")])
        self.assertEqual(c["score"], 100)
        self.assertEqual(c["kind"], "index_not_probability")

    def test_unavailable_indicators_are_listed_not_estimated(self):
        out = liquidity.analyze({}, {}, [], None, {}, NOW)
        ids = {i["id"]: i for i in out["indicators"]}
        for key in ("global_m2", "bank_cds", "private_credit", "move"):
            self.assertEqual(ids[key]["status"], "unavailable")
            self.assertNotIn("latest", ids[key])
        self.assertEqual(ids["hy_oas"]["status"], "not_fetched")
        self.assertIsNone(out["scores"]["credit_level"]["score"])
        self.assertTrue(out["vulnerability_vs_active"]["state"].startswith("Insufficient"))

    def test_vulnerable_vs_active(self):
        fred = {"BAMLH0A0HYM2": daily(300, 5.0, 0.0), "BAMLH0A3HYC": daily(300, 14.0, 0.0), "VIXCLS": daily(300, 14.0, 0.0)}
        emily = {"scores": {"vulnerability": 70, "active": 10}}
        out = liquidity.analyze(fred, emily, [], None, {}, NOW)
        self.assertEqual(out["vulnerability_vs_active"]["state"], "Vulnerable, not in active crisis")
        fred["BAMLH0A0HYM2"] = daily(300, 3.0, 0.02)  # +40 bp per 20 obs
        fred["VIXCLS"] = daily(300, 40.0, 0.0)
        emily = {"scores": {"vulnerability": 70, "active": 65}}
        out = liquidity.analyze(fred, emily, [], None, {}, NOW)
        self.assertTrue(out["vulnerability_vs_active"]["state"].startswith("Active stress"))


class RegimeTests(unittest.TestCase):
    def test_uncertain_when_no_evidence(self):
        out = regime.detect({"btc": {}, "equities": {}, "credit": {}})
        for m in out["markets"].values():
            self.assertEqual(m["state"], "uncertain")
        self.assertEqual(out["system_state"], "No stress regime dominates the available evidence")

    def test_clear_and_mixed(self):
        f = {"fear_greed": 5, "mvrv": 0.8, "drawdown_from_ath_pct": -65, "rsi14": 25, "vol30": 0.8, "vol90": 0.6, "emily_active": 55}
        out = regime.detect({"btc": f, "equities": {}, "credit": {}})
        btc = out["markets"]["btc"]
        self.assertEqual(btc["primary"], "capitulation")
        scores = {r["regime"]: r for r in btc["regimes"]}
        self.assertEqual(scores["capitulation"]["score"], 1.0)
        # Capitulation 8/9 and accumulation 7/8: within ten points of each other, so the read is mixed.
        f2 = {"drawdown_from_ath_pct": -60, "fear_greed": 10, "vol30": 0.5, "vol90": 0.6, "momentum_30d_pct": 12, "funding_pct": 0.0,
              "stablecoin_7d_pct": 1.0, "mvrv": 0.95, "rsi14": 28, "emily_active": 55}
        out2 = regime.detect({"btc": f2, "equities": {}, "credit": {}})
        self.assertEqual(out2["markets"]["btc"]["state"], "mixed")
        self.assertIn("Capitulation", out2["markets"]["btc"]["label"])
        self.assertIn("Accumulation", out2["markets"]["btc"]["label"])

    def test_regimes_are_independent_of_order(self):
        # A recovery can be detected without any prior capitulation state.
        f = {"reclaimed_sma200": True, "rebound_from_90d_low_pct": 40, "sma50_vs_sma200_pct": 2, "credit_velocity": 10, "stablecoin_7d_pct": 1}
        self.assertEqual(regime.detect({"btc": f, "equities": {}, "credit": {}})["markets"]["btc"]["primary"], "recovery")

    def test_active_crisis_needs_two_markets_and_emily(self):
        btc = {"emily_forced_deleveraging": 90, "oi_change_7d_pct": -30, "momentum_7d_pct": -10, "funding_pct": -0.01, "sma50_gap_pct": -5}
        eq = {"vix": 45, "sp_5obs_pct": -9, "vix_5obs_pct": 60, "sp_drawdown_pct": -25}
        one = regime.detect({"btc": btc, "equities": {}, "credit": {}}, {"active": 80})
        self.assertTrue(one["system_state"].startswith("Contained active stress"))
        two_low = regime.detect({"btc": btc, "equities": eq, "credit": {}}, {"active": 40})
        self.assertFalse(two_low["system_state"].startswith("Active crisis"))
        two = regime.detect({"btc": btc, "equities": eq, "credit": {}}, {"active": 70})
        self.assertTrue(two["system_state"].startswith("Active crisis"))

    def test_missing_conditions_reduce_coverage_not_score(self):
        res = regime.evaluate(regime.BTC_RULES, {"fear_greed": 5})
        cap = next(r for r in res if r["regime"] == "capitulation")
        self.assertEqual(cap["score"], 1.0)
        self.assertLess(cap["coverage"], 0.5)
        self.assertEqual(regime.classify(res)["state"], "uncertain")


if __name__ == "__main__":
    unittest.main()
