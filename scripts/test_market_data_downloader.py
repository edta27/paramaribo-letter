"""Offline checks for delisted-coin reporting in the market-data downloader."""

from __future__ import annotations

import importlib.util
import json
import unittest
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "public" / "notebooks" / "market-data-downloader.py"
NOTEBOOK = ROOT / "public" / "notebooks" / "market-data-downloader.ipynb"


def load_downloader():
    spec = importlib.util.spec_from_file_location("market_data_downloader", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


DL = load_downloader()


def hourly_frame(start, volumes):
    times = pd.date_range(start, periods=len(volumes), freq="h", tz="UTC")
    return pd.DataFrame({"time_utc": times.strftime("%Y-%m-%d %H:%M:%S"), "volume": volumes, "t": times})


class LastTradeTests(unittest.TestCase):
    def test_no_positive_volume_is_not_a_first_row_trade(self):
        df = hourly_frame("2026-01-02 00:00", [0, 0, 0, 0])
        last_trade = DL.last_positive_volume_index(df.volume)
        frozen = DL.frozen_candle_count(len(df), last_trade, "1h")
        last_trade_utc = DL.format_utc_iso(df.t.iloc[last_trade]) if last_trade is not None else ""

        self.assertIsNone(last_trade)
        self.assertEqual(frozen, len(df))
        self.assertEqual(last_trade_utc, "")
        self.assertNotEqual(last_trade_utc, DL.format_utc_iso(df.t.iloc[0]))

    def test_no_trades_trims_every_candle(self):
        df = hourly_frame("2026-01-02 00:00", [0, 0, 0])
        kept = DL.trim_after_last_trade(df, "")
        self.assertEqual(len(kept), 0)

    def test_hourly_trim_keeps_the_last_trading_hour(self):
        df = hourly_frame("2026-01-02 13:00", [4, 3, 2, 0, 0])
        last_trade = DL.last_positive_volume_index(df.volume)
        last_trade_utc = DL.format_utc_iso(df.t.iloc[last_trade])

        self.assertEqual(last_trade_utc, "2026-01-02T15:00:00Z")
        kept = DL.trim_after_last_trade(df, last_trade_utc)
        self.assertEqual(list(kept.time_utc), [
            "2026-01-02 13:00:00",
            "2026-01-02 14:00:00",
            "2026-01-02 15:00:00",
        ])

        date_only_midnight = pd.to_datetime("2026-01-02", utc=True)
        dropped_by_date = df.loc[pd.to_datetime(df.time_utc, utc=True) <= date_only_midnight]
        self.assertEqual(len(dropped_by_date), 0)

    def test_date_only_cutoff_keeps_the_whole_utc_day(self):
        df = hourly_frame("2026-01-02 13:00", [4, 3, 2, 0])
        kept = DL.trim_after_last_trade(df, "2026-01-02")
        self.assertEqual(list(kept.time_utc), [
            "2026-01-02 13:00:00",
            "2026-01-02 14:00:00",
            "2026-01-02 15:00:00",
            "2026-01-02 16:00:00",
        ])

    def test_short_frozen_tail_is_ignored_when_a_trade_exists(self):
        self.assertEqual(DL.frozen_candle_count(10, 8, "1h"), 0)
        self.assertEqual(DL.frozen_candle_count(40, 8, "1h"), 31)

    def test_report_keeps_deprecated_data_stops_early_alias(self):
        source = SCRIPT.read_text()
        self.assertIn('"data_stops_early": ended', source)
        self.assertIn("deprecated alias of stopped_trading", source)
        self.assertIn("ISO 8601", source)
        self.assertNotIn("traded[-1] if len(traded) else 0", source)

    def test_notebook_matches_script_apart_from_colab_cells(self):
        notebook = json.loads(NOTEBOOK.read_text())
        step1 = "".join(notebook["cells"][1]["source"])
        self.assertTrue(step1.startswith("#@title Step 1: Download the data\n"))
        self.assertEqual(step1.split("\n", 1)[1], SCRIPT.read_text())
        self.assertIn("google.colab", "".join(notebook["cells"][2]["source"]))


if __name__ == "__main__":
    unittest.main()
