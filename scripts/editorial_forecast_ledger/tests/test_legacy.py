import unittest
from pathlib import Path

from editorial_forecast_ledger.common import ROOT
from editorial_forecast_ledger.legacy import extract_issue


ISSUE_40 = ROOT / "public" / "issue-pages" / "2026-12-25-the-fifty-thousand-wick-printed.html"


class LegacyTests(unittest.TestCase):
    def test_issue_40_weights_quoted_and_unscorable(self):
        html = ISSUE_40.read_text(encoding="utf-8")
        item = extract_issue("2026-12-25-the-fifty-thousand-wick-printed", html)
        tables = [f for f in item["extracted_forecasts"] if f["kind"] == "scenario_weight_table"]
        self.assertEqual(len(tables), 1)
        pcts = [row["published_probability_pct"] for row in tables[0]["outcomes"]]
        self.assertEqual(pcts, [8.0, 26.0, 58.0, 8.0])
        self.assertIn("unscorable_no_fixed_horizon", item["status"])
        self.assertFalse(item["outcomes_assigned"])
        self.assertFalse(item["scores_assigned"])
        self.assertTrue(any("not a calendar" in q.lower() for q in item["horizon_quotes"]))
        labels = [row["published_cells"]["Path"] for row in tables[0]["outcomes"]]
        self.assertEqual(labels[0], "July low reclaimed")

    def test_legacy_extract_does_not_invent_horizon_timestamps(self):
        html = ISSUE_40.read_text(encoding="utf-8")
        item = extract_issue("2026-12-25-the-fifty-thousand-wick-printed", html)
        blob = str(item)
        self.assertNotIn("horizon_start", blob)
        self.assertNotIn("2026-12-26T00:00:00Z", blob)

    def test_prose_weights_are_quoted_from_early_issues(self):
        bench = (ROOT / "public" / "issue-pages" / "2026-08-26-full-bench.html").read_text(encoding="utf-8")
        item = extract_issue("2026-08-26-full-bench", bench)
        named = {f["label"]: f["published_probability_pct"] for f in item["extracted_forecasts"] if f["kind"] == "prose_named_weight"}
        self.assertEqual(named, {"Bull": 20.0, "Base": 50.0, "Bear": 30.0})
        floor = (ROOT / "public" / "issue-pages" / "2026-08-28-y-thirty-eight-floor.html").read_text(encoding="utf-8")
        item = extract_issue("2026-08-28-y-thirty-eight-floor", floor)
        triples = [f for f in item["extracted_forecasts"] if f["kind"] == "prose_bull_base_bear"]
        self.assertEqual(triples[0]["published_probability_pct"], {"bull": 20.0, "base": 50.0, "bear": 30.0})
        self.assertFalse(item["scores_assigned"])
