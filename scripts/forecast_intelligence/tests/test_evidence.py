import unittest
from datetime import datetime, timedelta, timezone

from forecast_intelligence import evidence
from forecast_intelligence.common import Observation, iso

NOW = datetime(2026, 12, 11, 15, 0, tzinfo=timezone.utc)


def ob(id, metric="m", value=1.0, source="fred", hours=1, cadence="daily_trading", kind="observation", **kw):
    at = iso(NOW - timedelta(hours=hours)) if hours is not None else None
    return Observation(id, metric, id, value, "u", source, at, kind=kind, cadence=cadence, **kw)


class FreshnessTests(unittest.TestCase):
    def test_statuses(self):
        self.assertEqual(evidence.freshness(ob("a", hours=10, cadence="crypto_24x7"), NOW)[0], "fresh")
        self.assertEqual(evidence.freshness(ob("a", hours=50, cadence="crypto_24x7"), NOW)[0], "delayed")
        self.assertEqual(evidence.freshness(ob("a", hours=100, cadence="crypto_24x7"), NOW)[0], "stale")
        self.assertEqual(evidence.freshness(ob("a", value=None), NOW)[0], "missing")
        self.assertEqual(evidence.freshness(ob("a", hours=None), NOW)[0], "unknown_time")
        self.assertEqual(evidence.freshness(ob("a", hours=-48), NOW)[0], "future_dated")

    def test_weekend_tolerance_for_trading_day_series(self):
        # A Friday close read on Monday afternoon is still fresh.
        self.assertEqual(evidence.freshness(ob("a", hours=72), NOW)[0], "fresh")

    def test_hypothesis_is_never_fresh_evidence(self):
        rec = evidence.verify([ob("h", kind="hypothesis", source="repo_hypothesis", cadence="static")], NOW)["records"][0]
        self.assertEqual(rec["tier"], "H")
        self.assertEqual(rec["classification"], "hypothesis (not evidence)")


class CorroborationTests(unittest.TestCase):
    def test_independent_sources_agree(self):
        c = evidence.corroborate([ob("a", "btc_price_usd", 100.0, "coinmetrics", 5), ob("b", "btc_price_usd", 101.0, "fred", 6)])
        self.assertEqual(c["btc_price_usd"]["status"], "corroborated")

    def test_conflict_detected(self):
        c = evidence.corroborate([ob("a", "btc_price_usd", 100.0, "coinmetrics", 5), ob("b", "btc_price_usd", 120.0, "fred", 6)])
        self.assertEqual(c["btc_price_usd"]["status"], "conflict")

    def test_shared_upstream_is_only_partial(self):
        self.assertEqual(evidence.independent("coingecko", "okx"), "partial")
        c = evidence.corroborate([ob("a", "x", 100.0, "coingecko", 5), ob("b", "x", 100.5, "okx", 5)])
        self.assertEqual(c["x"]["status"], "partially_corroborated")

    def test_far_apart_times_are_not_compared(self):
        c = evidence.corroborate([ob("a", "btc_price_usd", 100.0, "coinmetrics", 5), ob("b", "btc_price_usd", 150.0, "fred", 200)])
        self.assertEqual(c["btc_price_usd"]["status"], "not_comparable")

    def test_single_source(self):
        self.assertEqual(evidence.corroborate([ob("a", "x")])["x"]["status"], "single_source")


class ReportTests(unittest.TestCase):
    def test_statement_checks(self):
        obs = [ob("fresh", hours=1), ob("stale", hours=5000), ob("hyp", kind="hypothesis", source="repo_hypothesis", cadence="static"),
               ob("gone", value=None)]
        rep = evidence.verify(obs, NOW, statements=[
            {"id": "s1", "text": "ok", "cites": ["fresh"]},
            {"id": "s2", "text": "none", "cites": []},
            {"id": "s3", "text": "hyp", "cites": ["hyp"]},
            {"id": "s4", "text": "stale", "cites": ["stale"]},
            {"id": "s5", "text": "missing", "cites": ["gone"]},
        ])
        st = {s["id"]: s for s in rep["statements"]}
        self.assertEqual(st["s1"]["status"], "supported")
        for k in ("s2", "s3", "s4", "s5"):
            self.assertEqual(st[k]["status"], "flagged", k)
        self.assertIn("cites hypothesis hyp as evidence", st["s3"]["problems"])

    def test_derived_inherits_stale_input(self):
        obs = [ob("in", hours=5000), Observation("d", "d", "d", 1.0, "u", "fi_engine", iso(NOW), kind="derived", derived_from=["in"])]
        rec = {r["id"]: r for r in evidence.verify(obs, NOW)["records"]}["d"]
        self.assertEqual(rec["freshness"], "stale")
        self.assertIn("input stale", rec["flags"])

    def test_derived_without_inputs_flagged(self):
        rec = evidence.verify([Observation("d", "d", "d", 1.0, "u", "fi_engine", iso(NOW), kind="derived")], NOW)["records"][0]
        self.assertIn("derived value without inputs", rec["flags"])

    def test_data_quality_grade_and_conflict_cap(self):
        good = [ob(f"r{i}", metric=f"m{i}", required=True) for i in range(10)]
        self.assertEqual(evidence.verify(good, NOW)["data_quality"], "A")
        half = good[:5] + [ob(f"x{i}", metric=f"n{i}", value=None, required=True) for i in range(5)]
        self.assertEqual(evidence.verify(half, NOW)["data_quality"], "C")
        conflict = good[:8] + [ob("p1", "btc_price_usd", 100.0, "coinmetrics", 1, required=True),
                               ob("p2", "btc_price_usd", 150.0, "fred", 1, required=True)]
        rep = evidence.verify(conflict, NOW)
        self.assertEqual(rep["required_usable_share"], 0.8)
        self.assertEqual(rep["data_quality"], "C")  # a conflicting required input caps the grade
        self.assertEqual(rep["conflicts"], ["btc_price_usd"])

    def test_correlated_pairs(self):
        a = [(f"2026-01-{d:02d}", float(d * d % 7)) for d in range(1, 31)]
        b = [(d, v * 2 + 1) for d, v in a]
        pairs = evidence.correlated_pairs({"a": a, "b": b}, min_obs=10)
        self.assertEqual(len(pairs), 1)
        self.assertGreater(pairs[0]["correlation"], 0.99)

    def test_reference_check(self):
        rep = evidence.verify([ob("ref", "btc_price_usd", 100.0, "coinmetrics", 2, cadence="crypto_24x7")], NOW)
        self.assertTrue(evidence.reference_check(rep, "ref")["ok"])
        rep = evidence.verify([ob("ref", "btc_price_usd", 100.0, "coinmetrics", 60, cadence="crypto_24x7")], NOW)
        self.assertFalse(evidence.reference_check(rep, "ref")["ok"])
        self.assertFalse(evidence.reference_check(rep, "nope")["ok"])


if __name__ == "__main__":
    unittest.main()
