import json
import unittest
from pathlib import Path

from editorial_forecast_ledger.common import LEDGER_PATH, LEGACY_PATH, PUBLIC_LEDGER_PATH, PUBLIC_LEGACY_PATH, ROOT
from editorial_forecast_ledger.ledger import fold, load


class CommittedLedgerTests(unittest.TestCase):
    def test_committed_chain_verifies_and_has_no_backfilled_forecasts(self):
        records = load(LEDGER_PATH)
        self.assertGreaterEqual(len(records), 1)
        self.assertEqual(records[0]["type"], "note")
        self.assertEqual(fold(records), {})
        public = json.loads(PUBLIC_LEDGER_PATH.read_text(encoding="utf-8"))
        self.assertEqual(public["entries"], len(records))
        self.assertEqual(public["head_hash"], records[-1]["hash"])
        self.assertEqual(public["issued_forecasts"], 0)
        self.assertEqual(public["separate_from"], "public/forecast-ledger.json")

    def test_legacy_register_covers_forty_issues_without_scores(self):
        data = json.loads(LEGACY_PATH.read_text(encoding="utf-8"))
        self.assertEqual(data["issue_count"], 40)
        issue_meta = [
            path for path in (ROOT / "public" / "issues").glob("*.json")
            if not path.name.endswith(".forecasts.json")
        ]
        self.assertEqual(len(issue_meta), 41)
        self.assertTrue(
            (ROOT / "public" / "issues" / "2027-01-01-the-wick-came-back.json").exists()
        )
        self.assertNotIn(
            "2027-01-01-the-wick-came-back",
            {issue["issue_slug"] for issue in data["issues"]},
        )
        for issue in data["issues"]:
            self.assertFalse(issue["outcomes_assigned"])
            self.assertFalse(issue["scores_assigned"])
        issue40 = next(i for i in data["issues"] if i["issue_slug"] == "2026-12-25-the-fifty-thousand-wick-printed")
        table = next(f for f in issue40["extracted_forecasts"] if f["kind"] == "scenario_weight_table")
        self.assertEqual([row["published_probability_pct"] for row in table["outcomes"]], [8.0, 26.0, 58.0, 8.0])
        self.assertIn("unscorable_no_fixed_horizon", issue40["status"])
        self.assertEqual(PUBLIC_LEGACY_PATH.read_text(encoding="utf-8"), LEGACY_PATH.read_text(encoding="utf-8"))

    def test_fi_ledger_and_catalog_are_untouched_by_this_package(self):
        catalog = Path(ROOT / "public" / "catalog.json")
        fi = Path(ROOT / "public" / "forecast-ledger.json")
        self.assertTrue(catalog.exists())
        self.assertTrue(fi.exists())
        self.assertNotIn("editorial-forecast-ledger", catalog.read_text(encoding="utf-8"))
