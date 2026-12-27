import json
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from forecast_intelligence import ledger

NOW = datetime(2026, 12, 11, 15, 0, tzinfo=timezone.utc)


def binary(fid, level=90.0, kind="daily_close_at_or_below", start="2026-12-12", end="2027-01-09", p=0.3, **kw):
    return {"forecast_id": fid, "forecast_type": "binary_event", "asset": "BTC", "issued_at": "2026-12-11T15:00:00Z",
            "probability": p, "batch_id": "FI-2026W50-BTC", "model_version": "t",
            "event": {"kind": kind, "level": level, "window_start": start, "window_end": end, "horizon_days": 30,
                      "price_source": "test"}, **kw}


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.path = self.dir / "ledger.jsonl"

    def test_append_load_chain(self):
        ledger.append(self.path, "issue", binary("A"), NOW)
        ledger.append(self.path, "issue", binary("B"), NOW)
        recs = ledger.load(self.path)
        self.assertEqual([r["seq"] for r in recs], [1, 2])
        self.assertEqual(recs[1]["prev_hash"], recs[0]["hash"])

    def test_tampering_is_detected(self):
        ledger.append(self.path, "issue", binary("A", p=0.3), NOW)
        ledger.append(self.path, "issue", binary("B"), NOW)
        lines = self.path.read_text().splitlines()
        rec = json.loads(lines[0])
        rec["payload"]["probability"] = 0.9  # silently "improve" a forecast
        lines[0] = json.dumps(rec)
        self.path.write_text("\n".join(lines) + "\n")
        with self.assertRaises(ledger.LedgerIntegrityError):
            ledger.load(self.path)

    def test_deleting_a_failed_forecast_is_detected(self):
        ledger.append(self.path, "issue", binary("A"), NOW)
        ledger.append(self.path, "issue", binary("B"), NOW)
        ledger.append(self.path, "issue", binary("C"), NOW)
        lines = self.path.read_text().splitlines()
        self.path.write_text("\n".join([lines[0], lines[2]]) + "\n")
        with self.assertRaises(ledger.LedgerIntegrityError):
            ledger.load(self.path)

    def test_append_only_check(self):
        self.assertTrue(ledger.verify_append_only("abc\n", "abc\ndef\n"))
        self.assertFalse(ledger.verify_append_only("abc\n", "abX\ndef\n"))

    def test_revision_keeps_original_scored(self):
        ledger.append(self.path, "issue", binary("A", p=0.3), NOW)
        ledger.append(self.path, "revision", binary("A-r1", p=0.5, supersedes="A"), NOW)
        state = ledger.fold(ledger.load(self.path))
        self.assertEqual(state["A"]["superseded_by"], "A-r1")
        self.assertEqual(ledger.revision_chain(state, "A-r1"), ["A", "A-r1"])
        prices = [(date(2026, 12, 12) + timedelta(days=i), 100.0) for i in range(40)]
        for payload in ledger.resolve_open(state, {"BTC": prices}):
            ledger.append(self.path, "resolution", payload, NOW)
        scored = ledger.scored_records(ledger.fold(ledger.load(self.path)))
        self.assertEqual({r["forecast_id"] for r in scored}, {"A", "A-r1"})
        self.assertTrue(next(r for r in scored if r["forecast_id"] == "A")["superseded"])

    def test_duplicate_and_orphan_records_rejected(self):
        ledger.append(self.path, "issue", binary("A"), NOW)
        ledger.append(self.path, "issue", binary("A"), NOW)
        with self.assertRaises(ledger.LedgerIntegrityError):
            ledger.fold(ledger.load(self.path))
        with self.assertRaises(ledger.LedgerIntegrityError):
            ledger.fold([{"seq": 1, "type": "resolution", "payload": {"forecast_id": "Z"}}])
        with self.assertRaises(ValueError):
            ledger.append(self.dir / "x.jsonl", "edit", {}, NOW)

    def test_resolve_binary(self):
        f = binary("A", level=90.0)
        days = [date(2026, 12, 11) + timedelta(days=i) for i in range(40)]
        # A qualifying close ON the issue date must not count (no look-ahead).
        prices = [(d, 85.0 if d == date(2026, 12, 11) else 100.0) for d in days]
        self.assertEqual(ledger.resolve_binary(f, prices)["outcome"], 0)
        hit = [(d, 89.0 if d == date(2026, 12, 20) else 100.0) for d in days]
        r = ledger.resolve_binary(f, hit)
        self.assertEqual((r["outcome"], r["resolved_on"]), (1, "2026-12-20"))
        self.assertIsNone(ledger.resolve_binary(f, [(d, 100.0) for d in days[:10]]))
        gappy = [(d, 100.0) for i, d in enumerate(days) if i % 3]
        self.assertEqual(ledger.resolve_binary(f, gappy)["status"], "data_gap")
        above = binary("B", level=110.0, kind="daily_close_at_or_above")
        self.assertEqual(ledger.resolve_binary(above, [(d, 111.0) for d in days])["outcome"], 1)

    def test_missing_and_duplicate_closes(self):
        f = binary('A', start='2026-12-12', end='2026-12-14')
        a, b, c = [date(2026, 12, 12) + timedelta(days=i) for i in range(3)]
        self.assertEqual(ledger.resolve_binary(f, [(a, 100), (a, 100), (c, 100)])['status'], 'data_gap')
        self.assertEqual(ledger.resolve_binary(f, [(a, 100), (a, 80), (b, 100), (c, 100)])['status'], 'data_gap')
        self.assertEqual(ledger.resolve_binary(f, [(c, 100), (a, 100), (b, 100)])['outcome'], 0)

    def test_resolve_range_and_timing(self):
        days = [date(2026, 12, 11) + timedelta(days=i) for i in range(100)]
        prices = [(d, 100.0 - (i if i < 20 else 20)) for i, d in enumerate(days)]
        rf = {"forecast_id": "R", "forecast_type": "price_range", "asset": "BTC", "price_range": {
            "horizon_end": "2027-01-10", "quantiles": {"0.05": 70, "0.25": 85, "0.5": 95, "0.75": 105, "0.95": 120}}}
        r = ledger.resolve_range(rf, prices)
        self.assertTrue(r["inside_90"])
        self.assertFalse(r["inside_50"])
        tf = {**binary("T", level=85.0, end="2027-03-10"), "forecast_type": "timing", "timing": {"median_days": 30, "window_days": [10, 50]}}
        t = ledger.resolve_timing(tf, prices)
        self.assertEqual(t["actual_days"], 15)
        self.assertEqual(t["error_days"], -15)
        self.assertTrue(t["inside_window"])


if __name__ == "__main__":
    unittest.main()
