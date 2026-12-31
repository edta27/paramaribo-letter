"""End-to-end Controller workflow on synthetic data in a temporary directory."""

import json
import math
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from forecast_intelligence import controller, ledger
from forecast_intelligence.tests import fixtures as fx

NOW = datetime(2026, 12, 11, 15, 30, tzinfo=timezone.utc)


class Env:
    def __init__(self, now=NOW, btc=None):
        self.root = Path(tempfile.mkdtemp())
        self.btc = btc or fx.cycle_series()
        self.pengu = fx.random_walk(date(2025, 12, 11), 365, 0.009, 0.06, 3)
        self.data = fx.write_data_dir(self.root, self.btc, self.pengu, now)
        self.pub = fx.write_public_dir(self.root, now, self.btc[-1][1])
        self.research = self.root / "research"
        self.research.mkdir()
        (self.research / "farside-btc-dec4-2026.csv").write_text("date,total_usd_m,ibit_usd_m\n2026-12-03,-100,-90\n2026-12-04,-50,-40\n")
        self.ledger = self.root / "ledger.jsonl"

    def run(self, now=NOW, publish=False, **kw):
        return controller.run(now=now, offline=True, publish=publish, public_dir=self.pub, research_dir=self.research,
                              data_dir=self.data, ledger_path=self.ledger, **kw)


class ControllerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.env = Env()
        cls.out = cls.env.run(skip_backtest=True)

    def test_all_engines_run(self):
        for name, status in self.out["status"].items():
            if name == "learning_backtest":
                self.assertEqual(status, "skipped in this run")
                continue
            self.assertTrue(status.startswith("functional"), f"{name}: {status}")

    def test_backtest_runs_when_enabled(self):
        out = Env().run()
        self.assertEqual(out["status"]["learning_backtest"], "functional")
        hold = out["backtest"]["segments"]["holdout"]
        self.assertGreater(hold["forecasts"], 0)
        self.assertIn("model_review", out["backtest"])

    def test_preview_writes_nothing(self):
        self.assertEqual(self.out["mode"], "preview")
        self.assertFalse(self.env.ledger.exists())
        self.assertGreater(self.out["ledger"]["pending_batch_size"], 0)

    def test_every_finding_has_a_disposition(self):
        ids = {f["id"] for f in self.out["challenger"]["findings"]}
        self.assertEqual(ids, {d["finding_id"] for d in self.out["challenger"]["dispositions"]})

    def test_labels_keep_indices_and_probabilities_apart(self):
        for s in self.out["liquidity"]["scores"].values():
            self.assertEqual(s["kind"], "index_not_probability")
        m = self.out["crypto"]["assets"]["PENGU"]["stress_matrix"]
        self.assertEqual(m["kind"], "conditional_ranges_not_probabilities")
        for e in self.out["forecasts"]["BTC"]["events"]:
            self.assertIn("uncalibrated", e["probability_kind"])

    def test_output_is_strict_json(self):
        path = self.env.root / "fi.json"
        controller.write_outputs(self.out, path, self.env.ledger, self.env.root / "pl.json")
        text = path.read_text()
        self.assertNotIn("NaN", text)
        self.assertNotIn("Infinity", text)
        json.loads(text)

    def test_statements_are_traceable(self):
        for s in self.out["executive"]["statement_checks"]:
            self.assertTrue(s["cites"], s["id"])

    def test_regression_schema(self):
        for key in ("executive", "regimes", "liquidity", "cycle", "forecasts", "scenarios", "crypto", "challenger",
                    "invalidation", "ledger", "backtest", "evidence", "rules", "institutions"):
            self.assertIn(key, self.out)


class PublishTests(unittest.TestCase):
    def test_weekly_batch_is_idempotent_and_append_only(self):
        env = Env()
        first = env.run(publish=True, skip_backtest=True)
        n = first["ledger"]["written"]["issued"]
        self.assertGreater(n, 0)
        text1 = env.ledger.read_text()
        again = env.run(now=NOW + timedelta(hours=6), publish=True, skip_backtest=True)
        self.assertEqual(again["ledger"]["written"]["issued"], 0)
        self.assertTrue(env.ledger.read_text().startswith(text1))
        recs = ledger.load(env.ledger)
        ids = [r["payload"]["forecast_id"] for r in recs if r["type"] == "issue"]
        self.assertEqual(len(ids), len(set(ids)))
        sample = next(r["payload"] for r in recs if r["payload"].get("forecast_type") == "binary_event")
        for field in ("forecast_id", "issued_at", "asset", "reference", "event", "probability", "supporting_evidence",
                      "invalidation", "model_version", "challenger_review", "reference_probability", "regime_label"):
            self.assertIn(field, sample)
        self.assertGreater(sample["event"]["window_start"], sample["reference"]["as_of"])

    def test_resolution_later_and_misses_are_kept(self):
        env = Env()
        env.run(publish=True, skip_backtest=True)
        # Extend BTC by 100 days of a crash and re-run later: forecasts resolve, none disappear.
        last_d, last_p = env.btc[-1]
        future = env.btc + [(last_d + timedelta(days=i), last_p * (1 - 0.006 * i)) for i in range(1, 101)]
        later = NOW + timedelta(days=100)
        fx.write_data_dir(env.root, future, env.pengu, later)
        out = env.run(now=later, publish=True, skip_backtest=True)
        live = out["ledger"]["live"]
        self.assertGreater(live["resolved_binary"], 0)
        self.assertFalse(live["calibration_status"]["calibration_claim_allowed"])
        issued = [r for r in ledger.load(env.ledger) if r["type"] == "issue"]
        self.assertGreaterEqual(len(issued), 2 * 10)

    def test_stale_reference_blocks_issuance(self):
        env = Env()
        out = env.run(now=NOW + timedelta(days=10), publish=True, skip_backtest=True)
        self.assertTrue(out["challenger"]["blocked_issuance"])
        self.assertEqual(out["ledger"]["written"]["issued"], 0)
        self.assertEqual(out["executive"]["confidence_grade"], "D")

    def test_live_price_move_after_close_does_not_block_issuance(self):
        env = Env()
        close = env.btc[-1][1]
        live = close * 1.032
        markets_path = env.data / "coingecko" / "markets.json"
        markets = json.loads(markets_path.read_text())
        for row in markets:
            if row.get("id") == "bitcoin":
                row["current_price"] = live
        markets_path.write_text(json.dumps(markets))
        emily = env.pub / "emily-live.js"
        text = emily.read_text()
        payload = json.loads(text[text.find("{"):text.rfind("}") + 1])
        payload["crypto"]["btc_price_usd"] = live
        emily.write_text("window.EMILY_LIVE=" + json.dumps(payload) + ";\n")
        out = env.run(publish=True, skip_backtest=True)
        close_rec = next(r for r in out["evidence"]["records"] if r["id"] == "coinmetrics:btc_close")
        self.assertEqual(close_rec["metric"], "btc_daily_close_usd")
        self.assertNotEqual(close_rec["corroboration"], "conflict")
        self.assertFalse(out["challenger"]["blocked_issuance"])
        self.assertGreater(out["ledger"]["written"]["issued"], 0)

    def test_same_day_daily_close_conflict_blocks_issuance(self):
        env = Env()
        path = env.data / "coingecko" / "bitcoin-daily.csv"
        rows = path.read_text().splitlines()
        last = rows[-1].split(",")
        last[1] = str(float(last[1]) * 1.05)
        rows[-1] = ",".join(last)
        path.write_text("\n".join(rows) + "\n")
        out = env.run(publish=True, skip_backtest=True)
        self.assertTrue(out["challenger"]["blocked_issuance"])
        self.assertEqual(out["ledger"]["written"]["issued"], 0)
        reason = out["challenger"]["findings"][0]["evidence"][0]
        self.assertIn("conflicts with another source", reason)
        self.assertIn("tolerance", reason)

    def test_missing_daily_close_peer_fails_closed(self):
        env = Env()
        (env.data / "coingecko" / "bitcoin-daily.csv").unlink()
        out = env.run(publish=True, skip_backtest=True)
        self.assertTrue(out["challenger"]["blocked_issuance"])
        self.assertEqual(out["ledger"]["written"]["issued"], 0)
        reason = out["challenger"]["findings"][0]["evidence"][0]
        self.assertIn("no comparable same-day daily close", reason)

    def test_future_dated_observations_are_ignored(self):
        env = Env()
        rows = [(NOW.date() - timedelta(days=i), 3.9) for i in range(400, 0, -1)] + [(NOW.date() + timedelta(days=3), 9.9)]
        fx.write_data_dir(env.root, env.btc, env.pengu, NOW, fred_overrides={"IORB": rows})
        out = env.run(skip_backtest=True)
        iorb = next(i for i in out["liquidity"]["indicators"] if i["id"] == "iorb")
        self.assertLessEqual(iorb["date"], NOW.date().isoformat())
        self.assertEqual(iorb["latest"], 3.9)

    def test_missing_emily_fails_closed(self):
        env = Env()
        (env.pub / "emily-live.js").unlink()
        with self.assertRaises(RuntimeError):
            env.run()

    def test_publish_guard(self):
        import os
        os.environ["GITHUB_REF"] = "refs/heads/controller/forecast-intelligence"
        try:
            with self.assertRaises(SystemExit):
                controller.main(["--publish", "--offline"])
        finally:
            del os.environ["GITHUB_REF"]


if __name__ == "__main__":
    unittest.main()
