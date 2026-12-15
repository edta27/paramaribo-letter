from datetime import date, timedelta
import unittest
from forecast_intelligence.controller import systemic_snapshot


class SystemicTest(unittest.TestCase):
    def test_trailing_window(self):
        end = date(2026, 12, 11)
        meta = {"fred:SP500": {"last": end.isoformat(), "status": "ok"}}
        rows = [(end - timedelta(days=n), 100 if n else 65) for n in reversed(range(252))]
        prices = [(end - timedelta(days=252), 200)] + rows
        self.assertEqual(systemic_snapshot(prices, meta, {})["equity"]["drawdown_pct"], 35)
        for bad in (rows[1:], rows[:-1], rows + rows[-1:], rows[:-1] + [(end, float("nan"))]):
            self.assertIsNone(systemic_snapshot(bad, meta, {})["equity"])
        self.assertIsNone(systemic_snapshot(rows, {}, {})["equity"])
        meta["fred:SP500"]["error"] = "download failed"
        self.assertIsNone(systemic_snapshot(rows, meta, {})["equity"])
