import json
import tempfile
import unittest
from pathlib import Path

from editorial_forecast_ledger import ledger
from editorial_forecast_ledger.schema import validate_correction, validate_forecast
from editorial_forecast_ledger.tests.fixtures import NOW, mece_forecast


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.path = self.dir / "ledger.jsonl"

    def test_append_load_chain(self):
        ledger.append(self.path, "issue", mece_forecast(), NOW)
        ledger.append(self.path, "issue", mece_forecast(forecast_id="ED-TEST-MECE-2"), NOW)
        recs = ledger.load(self.path)
        self.assertEqual([r["seq"] for r in recs], [1, 2])
        self.assertEqual(recs[1]["prev_hash"], recs[0]["hash"])

    def test_tampering_is_detected(self):
        ledger.append(self.path, "issue", mece_forecast(), NOW)
        ledger.append(self.path, "issue", mece_forecast(forecast_id="ED-TEST-MECE-2"), NOW)
        lines = self.path.read_text().splitlines()
        rec = json.loads(lines[0])
        rec["payload"]["outcomes"][0]["published_probability_pct"] = 90
        lines[0] = json.dumps(rec)
        self.path.write_text("\n".join(lines) + "\n")
        with self.assertRaises(ledger.LedgerIntegrityError):
            ledger.load(self.path)

    def test_deleting_a_line_is_detected(self):
        ledger.append(self.path, "issue", mece_forecast(), NOW)
        ledger.append(self.path, "issue", mece_forecast(forecast_id="ED-TEST-MECE-2"), NOW)
        ledger.append(self.path, "issue", mece_forecast(forecast_id="ED-TEST-MECE-3"), NOW)
        lines = self.path.read_text().splitlines()
        self.path.write_text("\n".join([lines[0], lines[2]]) + "\n")
        with self.assertRaises(ledger.LedgerIntegrityError):
            ledger.load(self.path)

    def test_correction_is_a_new_entry(self):
        original = mece_forecast()
        ledger.append(self.path, "issue", original, NOW)
        replacement = mece_forecast()
        replacement["resolution"]["data_source"] = "coinbase_exchange_btc_usd_utc_daily_close"
        replacement["notes"] = "Corrected a clerical source label. Published weights unchanged."
        correction = {
            "forecast_id": original["forecast_id"],
            "reason": "clerical source label; published probabilities unchanged",
            "replacement": replacement,
        }
        self.assertEqual(validate_correction(correction, original), [])
        ledger.append(self.path, "correction", correction, NOW)
        recs = ledger.load(self.path)
        self.assertEqual(len(recs), 2)
        self.assertEqual(recs[0]["type"], "issue")
        self.assertEqual(recs[1]["type"], "correction")
        self.assertEqual(recs[0]["payload"]["outcomes"][0]["published_probability_pct"], 10)
        state = ledger.fold(recs)
        self.assertEqual(state[original["forecast_id"]]["forecast"]["notes"], replacement["notes"])
        self.assertEqual(validate_forecast(state[original["forecast_id"]]["forecast"]), [])

    def test_correction_cannot_silently_rewrite_weights(self):
        original = mece_forecast()
        replacement = mece_forecast()
        replacement["outcomes"][0]["published_probability_pct"] = 50
        replacement["outcomes"][0]["probability"] = 0.50
        replacement["outcomes"][3]["published_probability_pct"] = 15
        replacement["outcomes"][3]["probability"] = 0.15
        problems = validate_correction({
            "forecast_id": original["forecast_id"],
            "reason": "make the score look better",
            "replacement": replacement,
        }, original)
        self.assertTrue(any("published probabilities" in p for p in problems))

    def test_append_only_prefix(self):
        self.assertTrue(ledger.verify_append_only("abc\n", "abc\ndef\n"))
        self.assertFalse(ledger.verify_append_only("abc\n", "abX\ndef\n"))
