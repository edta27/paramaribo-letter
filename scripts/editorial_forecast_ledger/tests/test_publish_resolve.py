"""Publish-time recording and horizon-gated resolution. No network."""

from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from editorial_forecast_ledger.common import (
    HISTORICAL_ISSUE_IDS_PATH,
    LEDGER_PATH,
    LEGACY_PATH,
    PUBLIC_LEDGER_PATH,
    ROOT,
)
from editorial_forecast_ledger.ledger import load
from editorial_forecast_ledger.publish import (
    PublishLedgerError,
    record_published_issues,
    refuse_sidecar_probability_gaps,
)
from editorial_forecast_ledger.resolve_write import write_resolutions
from editorial_forecast_ledger.tests.fixtures import AFTER, binary_forecast, mece_forecast, week_prices

CATALOG = ROOT / "public" / "catalog.json"
ISSUE40_HTML = (
    ROOT / "public" / "issues" / "2026-12-25-the-fifty-thousand-wick-printed.body.html"
).read_text(encoding="utf-8")


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class PublishResolveTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.issues = self.dir / "issues"
        self.issues.mkdir()
        self.ledger = self.dir / "ledger.jsonl"
        self.public = self.dir / "editorial-forecast-ledger.json"
        shutil.copy(LEDGER_PATH, self.ledger)
        shutil.copy(PUBLIC_LEDGER_PATH, self.public)
        self.genesis = self.ledger.read_text(encoding="utf-8")
        self.legacy_before = LEGACY_PATH.read_text(encoding="utf-8")
        self.catalog_before = _sha(CATALOG)
        self.prod_ledger_before = LEDGER_PATH.read_text(encoding="utf-8")
        self.prod_public_before = PUBLIC_LEDGER_PATH.read_text(encoding="utf-8")

    def tearDown(self):
        self.assertEqual(LEGACY_PATH.read_text(encoding="utf-8"), self.legacy_before)
        self.assertEqual(_sha(CATALOG), self.catalog_before)
        self.assertEqual(LEDGER_PATH.read_text(encoding="utf-8"), self.prod_ledger_before)
        self.assertEqual(PUBLIC_LEDGER_PATH.read_text(encoding="utf-8"), self.prod_public_before)
        self.assertTrue(self.ledger.read_text(encoding="utf-8").startswith(self.genesis))

    def _write_issue(self, issue_id: str, html: str, meta_extra: dict | None = None, forecasts=None):
        meta = {
            "id": issue_id,
            "date": "2027-01-02",
            "kicker": "Vol. 1 · Test",
            "title": "Test issue",
            "dek": "Fixture",
            "cover": "images/cover-squeeze.png",
            "byline": "The Paramaribo Letter",
        }
        if meta_extra:
            meta.update(meta_extra)
        (self.issues / f"{issue_id}.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
        (self.issues / f"{issue_id}.body.html").write_text(html, encoding="utf-8")
        if forecasts is not None:
            (self.issues / f"{issue_id}.forecasts.json").write_text(
                json.dumps(forecasts, indent=2) + "\n", encoding="utf-8"
            )

    def _record(self, **kwargs):
        return record_published_issues(
            issues_dir=self.issues,
            ledger_path=self.ledger,
            public_path=self.public,
            historical_path=HISTORICAL_ISSUE_IDS_PATH,
            **kwargs,
        )

    def test_historical_issues_are_not_backfilled(self):
        result = record_published_issues(dry_run=True)
        planned_ids = [item["payload"].get("issue_id") for item in result["planned"]]
        self.assertTrue(planned_ids)
        self.assertEqual(set(planned_ids), {"2027-01-01-the-wick-came-back"})
        self.assertEqual(
            [item["payload"].get("forecast_id") for item in result["planned"]],
            ["q1-close-above-50k", "q2-trade-below-40810"],
        )
        for item in result["planned"]:
            self.assertEqual(item["recorded_at"], "2027-01-02T04:22:53Z")
            self.assertEqual(item["payload"]["issued_at"], "2027-01-02T04:22:53Z")
            self.assertEqual(item["payload"]["research_data_cutoff"], "2027-01-02T00:00:00Z")
            self.assertEqual(item["payload"]["freeze_at"], "2027-01-01T14:01:11Z")
            self.assertEqual(item["payload"]["horizon"]["start"], "2027-01-03T00:00:00Z")
        self.assertEqual(len(result["skipped_historical"]), 40)
        self.assertEqual(self.ledger.read_text(encoding="utf-8"), self.genesis)

    def test_structured_forecast_is_recorded_at_freeze_before_any_outcome(self):
        issue_id = "2027-01-02-fixture-issue"
        forecast = mece_forecast(issue_id=issue_id, issue_slug=issue_id, forecast_id="ED-FIXTURE-1")
        self._write_issue(
            issue_id,
            "<p>As of 31 December 2026, 14:05:00 UTC. Structured fixture.</p>",
            meta_extra={"freeze_at": "2026-12-31T14:05:00Z"},
            forecasts={"freeze_at": "2026-12-31T14:05:00Z", "forecasts": [forecast]},
        )
        dry = self._record(dry_run=True, issue_ids=[issue_id])
        self.assertEqual(len(dry["planned"]), 1)
        self.assertEqual(dry["planned"][0]["type"], "issue")
        self.assertEqual(self.ledger.read_text(encoding="utf-8"), self.genesis)

        written = self._record(issue_ids=[issue_id])
        self.assertEqual(written["written"], 1)
        recs = load(self.ledger)
        self.assertEqual(recs[0]["payload"]["kind"], "ledger_opened")
        self.assertEqual(recs[1]["type"], "issue")
        self.assertEqual(recs[1]["recorded_at"], "2026-12-31T14:05:00Z")
        self.assertEqual(recs[1]["payload"]["forecast_id"], "ED-FIXTURE-1")
        public = json.loads(self.public.read_text(encoding="utf-8"))
        self.assertEqual(public["issued_forecasts"], 1)
        self.assertEqual(public["head_hash"], recs[-1]["hash"])

        again = self._record(issue_ids=[issue_id])
        self.assertEqual(again["written"], 0)
        self.assertEqual(again["skipped_existing"], [issue_id])
        self.assertEqual(len(load(self.ledger)), 2)

    def test_changed_freeze_after_record_fails_closed(self):
        issue_id = "2027-01-02-freeze-rewrite"
        forecast = mece_forecast(issue_id=issue_id, issue_slug=issue_id, forecast_id="ED-FREEZE-1")
        self._write_issue(
            issue_id,
            "<p>Structured fixture with explicit issuance clocks.</p>",
            forecasts={"freeze_at": "2026-12-31T14:05:00Z", "forecasts": [forecast]},
        )
        self._record(issue_ids=[issue_id])
        before = self.ledger.read_text(encoding="utf-8")
        sidecar = self.issues / f"{issue_id}.forecasts.json"
        payload = json.loads(sidecar.read_text(encoding="utf-8"))
        payload["freeze_at"] = "2026-12-31T15:00:00Z"
        sidecar.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        with self.assertRaises(PublishLedgerError):
            self._record(issue_ids=[issue_id])
        self.assertEqual(self.ledger.read_text(encoding="utf-8"), before)
        self.assertEqual(load(self.ledger)[1]["recorded_at"], "2026-12-31T14:05:00Z")

    def test_fractional_second_freeze_rebuild_is_idempotent(self):
        issue_id = "2027-01-02-fractional-freeze"
        forecast = mece_forecast(issue_id=issue_id, issue_slug=issue_id, forecast_id="ED-FRAC-1")
        self._write_issue(
            issue_id,
            "<p>Structured fixture with a fractional freeze clock.</p>",
            forecasts={"freeze_at": "2026-12-31T14:05:00.123Z", "forecasts": [forecast]},
        )
        first = self._record(issue_ids=[issue_id])
        self.assertEqual(first["written"], 1)
        recs = load(self.ledger)
        self.assertEqual(recs[1]["recorded_at"], "2026-12-31T14:05:00Z")
        before = self.ledger.read_text(encoding="utf-8")
        again = self._record(issue_ids=[issue_id])
        self.assertEqual(again["written"], 0)
        self.assertEqual(again["skipped_existing"], [issue_id])
        self.assertEqual(self.ledger.read_text(encoding="utf-8"), before)

    def test_missing_horizon_is_flagged_not_invented(self):
        issue_id = "2027-01-02-flagged-issue"
        forecast = mece_forecast(issue_id=issue_id, issue_slug=issue_id, forecast_id="ED-FLAG-1")
        del forecast["horizon"]
        self._write_issue(
            issue_id,
            "<p>As of 2 January 2027, 14:05:00 UTC.</p>",
            forecasts={"freeze_at": "2026-12-31T14:05:00Z", "forecasts": [forecast]},
        )
        result = self._record(issue_ids=[issue_id])
        self.assertEqual(result["written"], 1)
        rec = load(self.ledger)[1]
        self.assertEqual(rec["type"], "flagged")
        self.assertEqual(rec["payload"]["status"], "flagged")
        self.assertFalse(rec["payload"]["counted_as_correct"])
        self.assertTrue(any("horizon" in flag for flag in rec["payload"]["flags"]))
        self.assertNotIn("horizon", rec["payload"].get("submitted") or {})
        public = json.loads(self.public.read_text(encoding="utf-8"))
        self.assertEqual(public["issued_forecasts"], 0)
        self.assertEqual(public["score_summary"]["n_unscorable"], 1)

    def test_html_without_structured_forecasts_is_flagged(self):
        issue_id = "2027-01-02-html-issue"
        html = ISSUE40_HTML.replace("25 December 2026, 8:05 a.m. Central / 14:05:28 UTC",
                                    "2 January 2027, 2:05 p.m. Central / 14:05:00 UTC")
        self._write_issue(issue_id, html)
        result = self._record(issue_ids=[issue_id])
        rec = load(self.ledger)[1]
        self.assertEqual(rec["type"], "flagged")
        self.assertEqual(rec["payload"]["extraction"], "html_flag_only")
        self.assertTrue(rec["payload"]["flags"])
        self.assertNotIn("horizon", rec["payload"])
        self.assertEqual(result["written"], 1)

    def test_missing_probability_fails_closed(self):
        issue_id = "2027-01-02-missing-prob"
        forecast = binary_forecast(issue_id=issue_id, issue_slug=issue_id, forecast_id="ED-MISS-P")
        del forecast["outcomes"][0]["published_probability_pct"]
        del forecast["outcomes"][0]["probability"]
        self._write_issue(
            issue_id,
            "<p>As of 2 January 2027, 14:05:00 UTC.</p>",
            forecasts={"freeze_at": "2026-12-31T14:05:00Z", "forecasts": [forecast]},
        )
        with self.assertRaises(PublishLedgerError) as raised:
            self._record(issue_ids=[issue_id])
        self.assertIn("missing numeric probability", str(raised.exception))
        self.assertEqual(self.ledger.read_text(encoding="utf-8"), self.genesis)

    def test_non_numeric_probability_fails_closed(self):
        issue_id = "2027-01-02-text-prob"
        forecast = binary_forecast(issue_id=issue_id, issue_slug=issue_id, forecast_id="ED-TEXT-P")
        forecast["outcomes"][0]["published_probability_pct"] = "thirty"
        forecast["outcomes"][0]["probability"] = "0.30x"
        self._write_issue(
            issue_id,
            "<p>As of 2 January 2027, 14:05:00 UTC.</p>",
            forecasts={"freeze_at": "2026-12-31T14:05:00Z", "forecasts": [forecast]},
        )
        with self.assertRaises(PublishLedgerError) as raised:
            self._record(issue_ids=[issue_id])
        self.assertIn("not numeric", str(raised.exception))
        self.assertEqual(self.ledger.read_text(encoding="utf-8"), self.genesis)
        sidecar = self.issues / f"{issue_id}.forecasts.json"
        with self.assertRaises(PublishLedgerError):
            refuse_sidecar_probability_gaps(self.issues)
        self.assertTrue(sidecar.exists())

    def test_late_forecast_records_real_issue_clocks_not_the_freeze(self):
        issue_id = "2027-01-02-late-clocks"
        forecast = binary_forecast(
            issue_id=issue_id,
            issue_slug=issue_id,
            forecast_id="ED-LATE-1",
            issued_at="2027-01-02T04:22:53Z",
            research_data_cutoff="2027-01-02T00:00:00Z",
            forecast_recorded_at="2027-01-02T04:22:53Z",
            data_used_through="2027-01-02T00:00:00Z",
            horizon={"start": "2027-01-03T00:00:00Z", "end": "2027-01-09T23:59:59Z"},
        )
        self._write_issue(
            issue_id,
            "<p>As of 1 January 2027, 14:01:11 UTC.</p>",
            forecasts={
                "freeze_at": "2027-01-01T14:01:11Z",
                "forecast_recorded_at": "2027-01-02T04:22:53Z",
                "data_used_through": "2027-01-02T00:00:00Z",
                "forecasts": [forecast],
            },
        )
        written = self._record(issue_ids=[issue_id])
        self.assertEqual(written["written"], 1)
        rec = load(self.ledger)[1]
        self.assertEqual(rec["recorded_at"], "2027-01-02T04:22:53Z")
        self.assertEqual(rec["payload"]["issued_at"], "2027-01-02T04:22:53Z")
        self.assertEqual(rec["payload"]["research_data_cutoff"], "2027-01-02T00:00:00Z")
        self.assertEqual(rec["payload"]["freeze_at"], "2027-01-01T14:01:11Z")
        self.assertNotEqual(rec["recorded_at"], rec["payload"]["freeze_at"])

    def test_cutoff_after_issued_at_fails_closed(self):
        issue_id = "2027-01-02-cutoff-after-issue"
        forecast = binary_forecast(
            issue_id=issue_id,
            issue_slug=issue_id,
            forecast_id="ED-CUTOFF-1",
            issued_at="2027-01-02T04:22:53Z",
            research_data_cutoff="2027-01-02T05:00:00Z",
            horizon={"start": "2027-01-03T00:00:00Z", "end": "2027-01-09T23:59:59Z"},
        )
        self._write_issue(
            issue_id,
            "<p>As of 1 January 2027, 14:01:11 UTC.</p>",
            forecasts={"freeze_at": "2027-01-01T14:01:11Z", "forecasts": [forecast]},
        )
        with self.assertRaises(PublishLedgerError) as raised:
            self._record(issue_ids=[issue_id])
        self.assertIn("research_data_cutoff is after issued_at", str(raised.exception))
        self.assertEqual(self.ledger.read_text(encoding="utf-8"), self.genesis)

    def test_issued_at_before_freeze_fails_closed(self):
        issue_id = "2027-01-02-issued-before-freeze"
        forecast = binary_forecast(issue_id=issue_id, issue_slug=issue_id, forecast_id="ED-EARLY-1")
        self._write_issue(
            issue_id,
            "<p>As of 2 January 2027, 14:05:00 UTC.</p>",
            forecasts={"freeze_at": "2027-01-02T14:05:00Z", "forecasts": [forecast]},
        )
        with self.assertRaises(PublishLedgerError) as raised:
            self._record(issue_ids=[issue_id])
        self.assertIn("issued_at is before the issue freeze", str(raised.exception))
        self.assertEqual(self.ledger.read_text(encoding="utf-8"), self.genesis)

    def test_cutoff_before_data_used_fails_closed(self):
        issue_id = "2027-01-02-cutoff-before-data"
        forecast = binary_forecast(
            issue_id=issue_id,
            issue_slug=issue_id,
            forecast_id="ED-DATA-1",
            issued_at="2027-01-02T04:22:53Z",
            research_data_cutoff="2027-01-01T14:01:11Z",
            data_used_through="2027-01-02T00:00:00Z",
            horizon={"start": "2027-01-03T00:00:00Z", "end": "2027-01-09T23:59:59Z"},
        )
        self._write_issue(
            issue_id,
            "<p>As of 1 January 2027, 14:01:11 UTC.</p>",
            forecasts={"freeze_at": "2027-01-01T14:01:11Z", "forecasts": [forecast]},
        )
        with self.assertRaises(PublishLedgerError) as raised:
            self._record(issue_ids=[issue_id])
        self.assertIn("research_data_cutoff is before the data actually used", str(raised.exception))
        self.assertEqual(self.ledger.read_text(encoding="utf-8"), self.genesis)

    def test_invalid_probabilities_fail_closed(self):
        issue_id = "2027-01-02-bad-issue"
        forecast = binary_forecast(issue_id=issue_id, issue_slug=issue_id, forecast_id="ED-BAD-1")
        forecast["outcomes"][0]["published_probability_pct"] = 90
        forecast["outcomes"][0]["probability"] = 0.90
        self._write_issue(
            issue_id,
            "<p>As of 2 January 2027, 14:05:00 UTC.</p>",
            forecasts={"freeze_at": "2026-12-31T14:05:00Z", "forecasts": [forecast]},
        )
        with self.assertRaises(PublishLedgerError):
            self._record(issue_ids=[issue_id])
        self.assertEqual(self.ledger.read_text(encoding="utf-8"), self.genesis)

    def test_duplicate_forecast_id_fails_closed(self):
        issue_id = "2027-01-02-dup-issue"
        forecast = mece_forecast(issue_id=issue_id, issue_slug=issue_id, forecast_id="ED-DUP-1")
        self._write_issue(
            issue_id,
            "<p>As of 2 January 2027, 14:05:00 UTC.</p>",
            forecasts={"freeze_at": "2026-12-31T14:05:00Z", "forecasts": [forecast, dict(forecast)]},
        )
        with self.assertRaises(PublishLedgerError):
            self._record(issue_ids=[issue_id])
        self.assertEqual(self.ledger.read_text(encoding="utf-8"), self.genesis)

    def test_missing_freeze_fails_closed(self):
        issue_id = "2027-01-02-nofreeze"
        forecast = mece_forecast(issue_id=issue_id, issue_slug=issue_id)
        self._write_issue(issue_id, "<p>No freeze clock here.</p>", forecasts=[forecast])
        with self.assertRaises(PublishLedgerError):
            self._record(issue_ids=[issue_id])
        self.assertEqual(self.ledger.read_text(encoding="utf-8"), self.genesis)

    def test_resolution_waits_for_horizon_and_scores_with_baselines(self):
        issue_id = "2027-01-02-resolve-issue"
        forecast = mece_forecast(
            issue_id=issue_id,
            issue_slug=issue_id,
            forecast_id="ED-RESOLVE-1",
        )
        self._write_issue(
            issue_id,
            "<p>As of 31 December 2026, 14:05:00 UTC.</p>",
            forecasts={"freeze_at": "2026-12-31T14:05:00Z", "forecasts": [forecast]},
        )
        self._record(issue_ids=[issue_id])
        prices = {"BTC-USD": week_prices([95] * 7), "BTC": week_prices([95] * 7)}
        before = write_resolutions(
            ledger_path=self.ledger,
            public_path=self.public,
            prices_by_product=prices,
            now=datetime(2027, 1, 3, 0, 0, tzinfo=timezone.utc),
            dry_run=False,
        )
        self.assertEqual(before["written"], 0)
        self.assertEqual(len(load(self.ledger)), 2)

        dry = write_resolutions(
            ledger_path=self.ledger,
            public_path=self.public,
            prices_by_product=prices,
            now=AFTER,
            dry_run=True,
        )
        self.assertEqual(len(dry["planned"]), 1)
        self.assertEqual(dry["planned"][0]["status"], "resolved")
        self.assertEqual(len(load(self.ledger)), 2)

        written = write_resolutions(
            ledger_path=self.ledger,
            public_path=self.public,
            prices_by_product=prices,
            now=AFTER,
        )
        self.assertEqual(written["written"], 1)
        recs = load(self.ledger)
        self.assertEqual(recs[-1]["type"], "resolution")
        self.assertEqual(recs[-1]["payload"]["outcome_id"], "D")
        self.assertIn("brier_multicategory", recs[-1]["payload"]["scores"])
        self.assertIn("baseline_uniform", recs[-1]["payload"]["scores"])
        self.assertIn("baseline_climatology", recs[-1]["payload"]["scores"])
        public = json.loads(self.public.read_text(encoding="utf-8"))
        self.assertEqual(public["score_summary"]["n_resolved"], 1)
        self.assertIsNotNone(public["score_summary"]["brier_multicategory"])

        again = write_resolutions(
            ledger_path=self.ledger,
            public_path=self.public,
            prices_by_product=prices,
            now=AFTER,
        )
        self.assertEqual(again["written"], 0)

    def test_flagged_forecasts_are_not_resolved(self):
        issue_id = "2027-01-02-flag-resolve"
        forecast = mece_forecast(issue_id=issue_id, issue_slug=issue_id, forecast_id="ED-FLAG-RES")
        del forecast["horizon"]
        self._write_issue(
            issue_id,
            "<p>As of 2 January 2027, 14:05:00 UTC.</p>",
            forecasts={"freeze_at": "2026-12-31T14:05:00Z", "forecasts": [forecast]},
        )
        self._record(issue_ids=[issue_id])
        result = write_resolutions(
            ledger_path=self.ledger,
            public_path=self.public,
            prices_by_product={"BTC-USD": week_prices([95] * 7), "BTC": week_prices([95] * 7)},
            now=AFTER,
        )
        self.assertEqual(result["written"], 0)
        self.assertEqual(load(self.ledger)[-1]["type"], "flagged")

    def test_forecasts_sidecar_is_not_treated_as_issue_metadata(self):
        import sys

        sys.path.insert(0, str(ROOT / "scripts"))
        import publish_letter

        sidecar = self.issues / "2027-01-02-sidecar.forecasts.json"
        sidecar.write_text('{"freeze_at":"2027-01-02T14:05:00Z","forecasts":[]}\n', encoding="utf-8")
        self.assertFalse(publish_letter.is_issue_metadata(sidecar))
        self.assertTrue(publish_letter.is_issue_metadata(self.issues / "2027-01-02-sidecar.json"))

        source = (ROOT / "scripts" / "publish_letter.py").read_text(encoding="utf-8")
        self.assertIn("is_issue_metadata", source)
        render = (ROOT / "scripts" / "render_issue_html.py").read_text(encoding="utf-8")
        topics = (ROOT / "scripts" / "build_topics.py").read_text(encoding="utf-8")
        self.assertIn('endswith(".forecasts.json")', render)
        self.assertIn('endswith(".forecasts.json")', topics)

    def test_publish_letter_dry_run_does_not_touch_catalog_or_ledger(self):
        import subprocess
        import sys

        proc = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "publish_letter.py"), "--dry-run"],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("dry-run editorial ledger planned 2", proc.stdout)
        self.assertIn("q1-close-above-50k", proc.stdout)
        self.assertIn("q2-trade-below-40810", proc.stdout)
        self.assertEqual(_sha(CATALOG), self.catalog_before)
        self.assertEqual(LEDGER_PATH.read_text(encoding="utf-8"), self.prod_ledger_before)


if __name__ == "__main__":
    unittest.main()
