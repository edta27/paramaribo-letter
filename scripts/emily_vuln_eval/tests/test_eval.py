"""Tests for the evaluation-only Emily vulnerability harness. No network access."""

from __future__ import annotations

import hashlib
import subprocess
import unittest
from datetime import date, timedelta
from pathlib import Path

from emily_vuln_eval.data import (
    FIXTURE_ROOT,
    HISTORY_PATH,
    ROOT,
    fred_snapshot,
    load_btc_ohlc,
    load_fred,
    load_manifest,
    load_published_history,
)
from emily_vuln_eval.evaluate import segment_for
from emily_vuln_eval.events import index_ohlc, label_origin, max_drawdown_from_close
from emily_vuln_eval.metrics import average_precision, fit_logistic, roc_auc, wilson_interval
from emily_vuln_eval.protocol import (
    CLAIMED_HORIZON,
    CONSUMER_LAG_DAYS,
    PROTOCOL_FROZEN_ON,
    PROTOCOL_ID,
    PUBLISHED_DEV_END,
    PUBLISHED_TEST_START,
    RECON_TEST_START,
)
from emily_vuln_eval.reconstruct import reconstruct_origin
from emily_vuln_eval.data import load_fear_greed, load_stablecoins

UNTOUCHED = [
    "scripts/update_emily.py",
    "public/emily-history.json",
    "public/emily-live.js",
    "public/catalog.json",
    "research/forecast-ledger.csv",
    "research/forecast-intelligence/ledger.jsonl",
]


def git(*args: str) -> str | None:
    try:
        return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return None


def _synth_ohlc(start: date, n: int, p0: float = 100.0) -> list[dict]:
    rows = []
    price = p0
    for i in range(n):
        day = start + timedelta(days=i)
        shock = -0.03 if i in {20, 21, 22} else 0.002
        open_ = price
        close = price * (1.0 + shock)
        high = max(open_, close) * 1.01
        low = min(open_, close) * 0.99
        rows.append({"date": day, "open": open_, "high": high, "low": low, "close": close, "volume": 1.0})
        price = close
    return rows


class ProtocolTests(unittest.TestCase):
    def test_protocol_is_frozen_and_horizon_is_absent(self):
        self.assertEqual(PROTOCOL_ID, "emily-vulnerability-eval-2026-12-31")
        self.assertEqual(PROTOCOL_FROZEN_ON, date(2026, 12, 31))
        self.assertIsNone(CLAIMED_HORIZON)
        self.assertEqual(PUBLISHED_TEST_START, date(2026, 11, 6))
        self.assertEqual(RECON_TEST_START, date(2025, 7, 1))

    def test_development_window_cannot_cross_holdout(self):
        self.assertEqual(
            segment_for(date(2026, 10, 20), 7, PUBLISHED_DEV_END, PUBLISHED_TEST_START, date(2026, 12, 30)),
            "development",
        )
        self.assertIsNone(segment_for(date(2026, 11, 1), 7, PUBLISHED_DEV_END, PUBLISHED_TEST_START, date(2026, 12, 30)))
        self.assertEqual(
            segment_for(date(2026, 11, 6), 7, PUBLISHED_DEV_END, PUBLISHED_TEST_START, date(2026, 12, 30)),
            "test",
        )


class FixtureTests(unittest.TestCase):
    def test_dated_fixtures_exist_and_do_not_include_incomplete_day(self):
        manifest = load_manifest()
        self.assertEqual(manifest["failures"], [])
        self.assertEqual(manifest["last_complete_utc_day"], "2026-12-30")
        hy = load_fred("BAMLH0A0HYM2")
        self.assertGreater(len(hy), 700)
        self.assertEqual(hy[-1][0], date(2026, 12, 29))
        btc = load_btc_ohlc("coinbase")
        self.assertEqual(btc[-1]["date"], date(2026, 12, 30))
        self.assertTrue((FIXTURE_ROOT / "fear-greed.csv").exists())
        self.assertTrue((FIXTURE_ROOT / "stablecoins-defillama.csv").exists())

    def test_published_history_is_read_not_rewritten(self):
        rows = load_published_history()
        self.assertGreaterEqual(len(rows), 80)
        self.assertEqual(rows[0]["date"], date(2026, 10, 6))
        digest = hashlib.sha256(HISTORY_PATH.read_bytes()).hexdigest()
        committed = git("show", "HEAD:public/emily-history.json")
        if committed is not None:
            self.assertEqual(digest, hashlib.sha256(committed.encode()).hexdigest())


class MetricTests(unittest.TestCase):
    def test_auc_and_precision_on_perfect_ranking(self):
        scores = [0.1, 0.2, 0.8, 0.9]
        labels = [0, 0, 1, 1]
        self.assertAlmostEqual(roc_auc(scores, labels), 1.0)
        self.assertAlmostEqual(average_precision(scores, labels), 1.0)
        self.assertIsNone(roc_auc([0.1, 0.2], [0, 0]))

    def test_average_precision_is_invariant_to_tied_score_order(self):
        scores = [0.5, 0.5, 0.5, 0.1]
        labels = [1, 0, 1, 0]
        first = average_precision(scores, labels)
        second = average_precision([0.5, 0.5, 0.5, 0.1], [0, 1, 1, 0])
        third = average_precision([0.1, 0.5, 0.5, 0.5], [0, 1, 0, 1])
        self.assertIsNotNone(first)
        self.assertAlmostEqual(first, second)
        self.assertAlmostEqual(first, third)
        # Two positives and one negative share the top score, then one negative.
        # Block precision after the tie is 2/3, so AP = (2 * 2/3) / 2 = 2/3.
        self.assertAlmostEqual(first, 2.0 / 3.0)

    def test_wilson_and_logistic_need_both_classes(self):
        lo, hi = wilson_interval(5, 10)
        self.assertLess(lo, 0.5)
        self.assertGreater(hi, 0.5)
        self.assertIsNone(fit_logistic([40, 41, 42, 43, 44, 45, 46, 47], [0, 0, 0, 0, 0, 0, 0, 0]))
        coef = fit_logistic([10, 20, 30, 40, 60, 70, 80, 90], [0, 0, 0, 0, 1, 1, 1, 1])
        self.assertIsNotNone(coef)
        self.assertGreater(coef[1], 0)


class LeakageTests(unittest.TestCase):
    def test_drawdown_uses_only_future_lows(self):
        rows = _synth_ohlc(date(2024, 1, 1), 40)
        by_date = index_ohlc(rows)
        origin = date(2024, 1, 10)
        dd = max_drawdown_from_close(by_date, origin, 7)
        expected = min(r["low"] for r in rows[10:17]) / rows[9]["close"] - 1.0
        self.assertAlmostEqual(dd, expected)
        labels = label_origin(by_date, [(date(2024, 1, 1), 3.0), (date(2024, 2, 15), 3.1)], origin)
        self.assertIn(labels["btc_dd_7d_20"], (0, 1))

    def test_reconstruction_ignores_future_prices(self):
        rows = load_btc_ohlc("coinbase")
        by_date = index_ohlc(rows)
        fred = {sid: load_fred(sid) for sid in (
            "VIXCLS", "DGS10", "BAMLH0A0HYM2", "DCOILWTICO", "DTWEXBGS", "SP500", "NASDAQCOM",
            "PCEC96", "DSPIC96", "PSAVERT", "UMCSENT", "CPIAUCSL",
        )}
        origin = date(2025, 8, 1)
        base = reconstruct_origin(origin, by_date, fred, load_fear_greed(), load_stablecoins())
        altered = {day: dict(bar) for day, bar in by_date.items()}
        for day, bar in altered.items():
            if day > origin:
                bar["close"] *= 0.2
                bar["low"] *= 0.2
                bar["high"] *= 0.2
                bar["open"] *= 0.2
        alt = reconstruct_origin(origin, altered, fred, load_fear_greed(), load_stablecoins())
        self.assertEqual(base["partial_vulnerability"], alt["partial_vulnerability"])
        self.assertEqual(base["partial_active"], alt["partial_active"])
        self.assertIsNotNone(base["partial_vulnerability"])

    def test_consumer_reconstruction_uses_live_45_day_fred_window(self):
        origin = date(2025, 8, 1)
        asof = origin - timedelta(days=CONSUMER_LAG_DAYS)
        live = fred_snapshot(load_fred("PCEC96"), asof, lookback_days=45)
        wide = fred_snapshot(load_fred("PCEC96"), asof, lookback_days=400)
        self.assertIsNotNone(live)
        self.assertLessEqual(live["observations"], 3)
        self.assertGreater(wide["observations"], live["observations"])


class LiveCodeUntouchedTests(unittest.TestCase):
    def test_protected_files_match_origin_main(self):
        if git("rev-parse", "--verify", "origin/main") is None:
            self.skipTest("origin/main not available")
        for rel in UNTOUCHED:
            base = git("show", f"origin/main:{rel}")
            if base is None:
                continue
            self.assertEqual((ROOT / rel).read_text(), base, f"{rel} changed")

    def test_eval_package_does_not_publish_or_notify(self):
        root = Path(__file__).resolve().parents[1]
        for path in root.glob("*.py"):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("publish_letter", text)
            self.assertNotIn("--notify", text)
            self.assertNotIn("catalog.json", text)


if __name__ == "__main__":
    unittest.main()
