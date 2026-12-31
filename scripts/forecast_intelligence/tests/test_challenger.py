import ast
import copy
import json
import unittest
from datetime import date
from pathlib import Path

from forecast_intelligence import challenger
from forecast_intelligence.common import iso
from forecast_intelligence.tests import fixtures as fx

FORBIDDEN = {"forecast", "controller", "regime", "liquidity", "crypto_stress", "history", "evidence", "ledger", "scoring", "sources"}


def packet():
    s = fx.cycle_series()
    return {"as_of": "2026-12-11T15:00:00Z", "asset": "BTC", "series": [[iso(d), p] for d, p in s],
            "indicators": {"fear_greed": 5, "mvrv": 0.9, "funding_pct": -0.001, "oi_change_7d_pct": -28, "stablecoin_7d_pct": 0.7},
            "cycle": {"stats": {"completed_cycles": 4, "days_peak_to_trough": {"max": 412}, "drawdown_pct": {"shallowest": -77, "deepest": -93},
                                "relief_rallies": {"count": 3, "median_gain_pct": 30}},
                      "current": {"days_since_peak": 428, "max_drawdown_pct": -62}},
            "stale_required": [], "structural_notes": ["note"]}


def draft(ok=True, cites=("coinmetrics:btc_close",)):
    return {"thesis": {"primary_regime": "forced_deleveraging", "evidence_ids": list(cites)},
            "events": [{"event_key": "BTC-below-80-90d", "probability": 0.2, "level_ratio": 0.8, "direction": "below", "horizon_days": 90},
                       {"event_key": "BTC-above-120-90d", "probability": 0.2, "level_ratio": 1.2, "direction": "above", "horizon_days": 90}],
            "assumptions": [{"text": "driftless", "basis": "assumption"}],
            "reference_check": {"ok": ok, "reason": "test"}}


class ChallengerTests(unittest.TestCase):
    def test_module_imports_only_shared_utilities(self):
        tree = ast.parse(Path(challenger.__file__).read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                names = {a.name for a in node.names} | {(node.module or "").split(".")[-1]}
                self.assertFalse(names & FORBIDDEN, f"challenger imports {names & FORBIDDEN}")
            if isinstance(node, ast.Import):
                for a in node.names:
                    self.assertNotIn(a.name.split(".")[-1], FORBIDDEN)

    def test_never_simply_agrees(self):
        r = challenger.review(packet(), draft())
        cats = {f["category"] for f in r["findings"]}
        self.assertIn("counter_thesis", cats)
        self.assertIn("failure_conditions", cats)
        self.assertIn("contradictory_evidence", cats)
        self.assertNotIn("agree", r["verdict"].lower())

    def test_confirmation_bias_and_its_cure(self):
        r = challenger.review(packet(), draft())
        self.assertIn("confirmation_bias", {f["category"] for f in r["findings"]})
        r2 = challenger.review(packet(), draft(cites=("coinmetrics:btc_close", "emily:sentiment")))
        self.assertNotIn("confirmation_bias", {f["category"] for f in r2["findings"]})

    def test_bad_reference_is_high_severity(self):
        r = challenger.review(packet(), draft(ok=False))
        f = next(f for f in r["findings"] if f["category"] == "data_integrity")
        self.assertEqual(f["severity"], "high")

    def test_does_not_mutate_inputs(self):
        p, d = packet(), draft()
        p0, d0 = copy.deepcopy(p), copy.deepcopy(d)
        challenger.review(p, d)
        self.assertEqual(json.dumps(p, sort_keys=True), json.dumps(p0, sort_keys=True))
        self.assertEqual(json.dumps(d, sort_keys=True), json.dumps(d0, sort_keys=True))

    def test_analog_flags_timing_analog_failure(self):
        r = challenger.review(packet(), draft())
        hist = next(f for f in r["findings"] if f["category"] == "historical_analogy")
        self.assertTrue(any("already failed" in e for e in hist["evidence"]))
        self.assertTrue(all(a["windows"] > 0 for a in r["alternatives"]))


if __name__ == "__main__":
    unittest.main()
