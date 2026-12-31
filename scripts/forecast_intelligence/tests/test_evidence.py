import json
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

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


class ReferencePriceAlignmentTests(unittest.TestCase):
    """Recorded 2026-12-31 CH-01 snapshot: daily close versus later live prints."""

    FIXTURE = json.loads((Path(__file__).with_name("fixtures") / "ch01_2026-12-31.json").read_text())
    AS_OF = datetime(2026, 12, 31, 1, 22, 35, tzinfo=timezone.utc)

    def _obs(self, oid, metric, value, source, observed_at, cadence="crypto_24x7"):
        return Observation(oid, metric, oid, value, "USD", source, observed_at, cadence=cadence, required=(oid == "coinmetrics:btc_close"))

    def test_tolerances_are_unchanged(self):
        self.assertEqual(evidence.CORROBORATION_RULES["btc_price_usd"], [(12, 0.03), (36, 0.06)])
        self.assertEqual(evidence.CORROBORATION_RULES["btc_daily_close_usd"], [(12, 0.03), (36, 0.06)])

    def test_recorded_live_vs_close_mismatch_is_not_a_daily_close_conflict(self):
        fx = self.FIXTURE
        close = fx["coinmetrics_priceusd"]
        peer = fx["coingecko_daily_close"]
        live = fx["live_prints"]
        # Reproduce the published bug: close and live prints share one metric.
        mixed = evidence.verify([
            self._obs("coinmetrics:btc_close", "btc_price_usd", close["value"], "coinmetrics", close["observed_at"]),
            self._obs("coingecko:btc", "btc_price_usd", live["coingecko"]["value"], "coingecko", live["coingecko"]["observed_at"]),
            self._obs("emily:btc_price", "btc_price_usd", live["emily_coinpaprika"]["value"], "coinpaprika", live["emily_coinpaprika"]["observed_at"]),
            self._obs("okx:btc_mid", "btc_price_usd", live["okx_mid"]["value"], "okx", live["okx_mid"]["observed_at"]),
        ], self.AS_OF)
        self.assertEqual(mixed["corroboration"]["btc_price_usd"]["status"], "conflict")
        mixed_ref = evidence.reference_check(mixed, "coinmetrics:btc_close")
        self.assertFalse(mixed_ref["ok"])
        self.assertIn("conflicts with another source", mixed_ref["reason"])

        aligned = evidence.verify([
            self._obs("coinmetrics:btc_close", "btc_daily_close_usd", close["value"], "coinmetrics", close["observed_at"]),
            self._obs("coingecko:btc_daily", "btc_daily_close_usd", peer["value"], "coingecko", close["observed_at"]),
            self._obs("coingecko:btc", "btc_price_usd", live["coingecko"]["value"], "coingecko", live["coingecko"]["observed_at"]),
            self._obs("emily:btc_price", "btc_price_usd", live["emily_coinpaprika"]["value"], "coinpaprika", live["emily_coinpaprika"]["observed_at"]),
            self._obs("okx:btc_mid", "btc_price_usd", live["okx_mid"]["value"], "okx", live["okx_mid"]["observed_at"]),
        ], self.AS_OF)
        self.assertEqual(aligned["corroboration"]["btc_daily_close_usd"]["status"], "corroborated")
        self.assertEqual(aligned["corroboration"]["btc_price_usd"]["status"], "partially_corroborated")
        ref = evidence.reference_check(aligned, "coinmetrics:btc_close", require_peer=True)
        self.assertTrue(ref["ok"], ref["reason"])
        daily_div = abs(close["value"] - peer["value"]) / max(close["value"], peer["value"])
        self.assertLess(daily_div, 0.03)

    def test_true_daily_close_conflict_still_blocks(self):
        fx = self.FIXTURE
        close = fx["coinmetrics_priceusd"]
        disagree = close["value"] * 1.05
        rep = evidence.verify([
            self._obs("coinmetrics:btc_close", "btc_daily_close_usd", close["value"], "coinmetrics", close["observed_at"]),
            self._obs("coingecko:btc_daily", "btc_daily_close_usd", disagree, "coingecko", close["observed_at"]),
        ], self.AS_OF)
        self.assertEqual(rep["corroboration"]["btc_daily_close_usd"]["status"], "conflict")
        ref = evidence.reference_check(rep, "coinmetrics:btc_close", require_peer=True)
        self.assertFalse(ref["ok"])
        self.assertIn("conflicts with another source", ref["reason"])
        self.assertIn("tolerance 0.03", ref["reason"])
        self.assertIn("coinmetrics:btc_close=", ref["reason"])
        self.assertIn("coingecko:btc_daily=", ref["reason"])
        self.assertEqual(ref["comparisons"][0]["tolerance"], 0.03)

    def test_stale_or_missing_reference_fails_closed(self):
        close = self.FIXTURE["coinmetrics_priceusd"]
        delayed_at = iso(self.AS_OF - timedelta(hours=60))
        delayed = evidence.verify([
            self._obs("coinmetrics:btc_close", "btc_daily_close_usd", close["value"], "coinmetrics", delayed_at),
            self._obs("coingecko:btc_daily", "btc_daily_close_usd", close["value"], "coingecko", delayed_at),
        ], self.AS_OF)
        delayed_ref = evidence.reference_check(delayed, "coinmetrics:btc_close", require_peer=True)
        self.assertFalse(delayed_ref["ok"])
        self.assertEqual(delayed_ref["freshness"], "delayed")

        stale_at = iso(self.AS_OF - timedelta(hours=80))
        stale = evidence.verify([
            self._obs("coinmetrics:btc_close", "btc_daily_close_usd", close["value"], "coinmetrics", stale_at),
            self._obs("coingecko:btc_daily", "btc_daily_close_usd", close["value"], "coingecko", stale_at),
        ], self.AS_OF)
        stale_ref = evidence.reference_check(stale, "coinmetrics:btc_close", require_peer=True)
        self.assertFalse(stale_ref["ok"])
        self.assertEqual(stale_ref["freshness"], "stale")

        missing = evidence.verify([
            Observation("coinmetrics:btc_close", "btc_daily_close_usd", "close", None, "USD", "coinmetrics", None,
                        cadence="crypto_24x7", required=True),
        ], self.AS_OF)
        missing_ref = evidence.reference_check(missing, "coinmetrics:btc_close", require_peer=True)
        self.assertFalse(missing_ref["ok"])
        self.assertIn("missing", missing_ref["reason"])

        no_peer = evidence.verify([
            self._obs("coinmetrics:btc_close", "btc_daily_close_usd", close["value"], "coinmetrics", close["observed_at"]),
            Observation("coingecko:btc_daily", "btc_daily_close_usd", "peer", None, "USD", "coingecko", None, cadence="crypto_24x7"),
        ], self.AS_OF)
        peer_ref = evidence.reference_check(no_peer, "coinmetrics:btc_close", require_peer=True)
        self.assertFalse(peer_ref["ok"])
        self.assertIn("no comparable same-day daily close", peer_ref["reason"])


if __name__ == "__main__":
    unittest.main()
