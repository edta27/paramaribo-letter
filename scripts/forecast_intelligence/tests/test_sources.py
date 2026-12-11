import json
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path

from forecast_intelligence import sources

NOW = datetime(2026, 12, 11, 15, tzinfo=timezone.utc)


class ParserTests(unittest.TestCase):
    def test_fred_both_headers_and_missing_values(self):
        new = "observation_date,DGS10\n2026-12-08,4.95\n2026-12-09,.\n2026-12-10,4.92\n"
        old = "DATE,DGS10\n2026-12-08,4.95\n"
        self.assertEqual(sources.parse_fred_csv(new, "DGS10"), [(date(2026, 12, 8), 4.95), (date(2026, 12, 10), 4.92)])
        self.assertEqual(len(sources.parse_fred_csv(old, "DGS10")), 1)

    def test_coinmetrics(self):
        payload = {"data": [{"asset": "btc", "time": "2026-12-09T00:00:00.000000000Z", "PriceUSD": "47000.5", "CapMVRVCur": "0.95"},
                            {"asset": "btc", "time": "2026-12-10T00:00:00.000000000Z", "PriceUSD": "bad"}]}
        rows = sources.parse_coinmetrics(payload)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["date"], date(2026, 12, 9))
        self.assertEqual(sources.coinmetrics_observed_at(date(2026, 12, 9)), "2026-12-10T00:00:00Z")

    def test_coingecko_drops_intraday_point_and_aligns_to_close(self):
        midnight = int(datetime(2026, 12, 10, tzinfo=timezone.utc).timestamp() * 1000)
        intraday = int(datetime(2026, 12, 10, 14, 3, tzinfo=timezone.utc).timestamp() * 1000)
        payload = {"prices": [[midnight, 0.003], [intraday, 0.0031]], "total_volumes": [[midnight, 5e7]], "market_caps": []}
        rows = sources.parse_coingecko_chart(payload)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["date"], date(2026, 12, 9))  # 00:00 on the 10th is the 9th's close
        self.assertEqual(rows[0]["volume"], 5e7)

    def test_okx_depth(self):
        payload = {"data": [{"ts": "1797000000000", "bids": [["100", "1", "0", "1"], ["99", "2", "0", "1"], ["97", "5", "0", "1"]],
                             "asks": [["101", "1", "0", "1"], ["102", "3", "0", "1"], ["104", "1", "0", "1"]]}]}
        d = sources.parse_okx_depth(payload)
        self.assertAlmostEqual(d["mid"], 100.5)
        self.assertAlmostEqual(d["bid_depth_2pct_usd"], 100 + 198)  # 97 is beyond 2% of 100.5
        self.assertAlmostEqual(d["ask_depth_2pct_usd"], 101 + 306)
        with self.assertRaises(RuntimeError):
            sources.parse_okx_depth({"data": [{"bids": [], "asks": []}]})

    def test_okx_depth_reports_limited_reach(self):
        payload = {"data": [{"bids": [["100", "1"], ["99.9", "1"]], "asks": [["100.1", "1"], ["100.2", "1"]]}]}
        d = sources.parse_okx_depth(payload)
        self.assertLess(d["measured_band_pct"], 2)
        self.assertIn("did not reach", d["note"])

    def test_solana_holders(self):
        largest = {"result": {"value": [{"uiAmountString": "40"}, {"uiAmountString": "10"}]}}
        supply = {"result": {"value": {"uiAmountString": "100"}}}
        h = sources.parse_solana_holders(largest, supply)
        self.assertEqual(h["top1_share"], 0.4)
        self.assertEqual(h["top20_share"], 0.5)
        self.assertIn("not holders", h["caveat"])


class SolanaFallbackTests(unittest.TestCase):
    def test_second_endpoint_used_when_first_is_rate_limited(self):
        data = Path(tempfile.mkdtemp())

        def fake(url, headers, body):
            if url == sources.SOLANA_RPC[0]:
                raise RuntimeError("HTTP Error 429: Too Many Requests")
            if url == sources.SOLANA_RPC[1]:
                method = json.loads(body)["method"]
                if method == "getTokenSupply":
                    return json.dumps({"result": {"value": {"uiAmountString": "100"}}}).encode()
                return json.dumps({"result": {"value": [{"uiAmountString": "25"}]}}).encode()
            raise RuntimeError("offline")

        orig = sources.time.sleep
        sources.time.sleep = lambda s: None
        try:
            m = sources.refresh({"PENGU": {"chain": "solana", "mint": "x"}}, NOW, data, fetch=fake, pause=0)
        finally:
            sources.time.sleep = orig
        self.assertEqual(m["solana:PENGU"]["status"], "ok")
        h = json.loads((data / "solana-holders.json").read_text())["PENGU"]
        self.assertEqual(h["endpoint"], sources.SOLANA_RPC[1])
        self.assertEqual(h["top1_share"], 0.25)


class RefreshTests(unittest.TestCase):
    def test_api_failure_keeps_cache_and_records_error(self):
        data = Path(tempfile.mkdtemp())
        (data / "fred").mkdir()
        (data / "fred" / "DGS10.csv").write_text("date,value\n2026-12-01,4.9\n")

        def failing(url, headers, body):
            raise TimeoutError("simulated outage")

        orig = sources.time.sleep
        sources.time.sleep = lambda s: None
        try:
            m = sources.refresh({"PENGU": {"coingecko_id": "pudgy-penguins", "okx_spot": "PENGU-USDT", "chain": "solana", "mint": "x"}},
                                NOW, data, fetch=failing, pause=0)
        finally:
            sources.time.sleep = orig
        self.assertEqual(m["fred:DGS10"]["status"], "error")
        self.assertIn("simulated outage", m["fred:DGS10"]["error"])
        self.assertEqual(sources.read_series_csv(data / "fred" / "DGS10.csv"), [(date(2026, 12, 1), 4.9)])
        self.assertEqual(m["coinmetrics:btc"]["status"], "error")
        self.assertIn("error", json.loads((data / "okx-depth.json").read_text())["PENGU"])

    def test_successful_refresh_writes_caches(self):
        data = Path(tempfile.mkdtemp())
        midnight = int(datetime(2026, 12, 10, tzinfo=timezone.utc).timestamp() * 1000)

        def fake(url, headers, body):
            if "fredgraph" in url:
                sid = url.split("id=")[1].split("&")[0]
                return f"observation_date,{sid}\n2026-12-09,1.0\n2026-12-10,2.0\n".encode()
            if "coinmetrics" in url:
                return json.dumps({"data": [{"time": f"20{10 + i // 365:02d}-01-01", "PriceUSD": str(100 + i)} for i in range(1)] * 0 +
                                  [{"time": (date(2020, 1, 1).fromordinal(date(2020, 1, 1).toordinal() + i)).isoformat(), "PriceUSD": str(100 + i)}
                                   for i in range(1200)]}).encode()
            if "coins/markets" in url:
                return json.dumps([{"id": "pudgy-penguins", "current_price": 0.003}]).encode()
            if "market_chart" in url:
                return json.dumps({"prices": [[midnight - 86400000 * i, 0.003] for i in range(40)], "total_volumes": []}).encode()
            if "okx" in url:
                return json.dumps({"data": [{"bids": [["1", "1"], ["0.97", "1"]], "asks": [["1.01", "1"], ["1.03", "1"]]}]}).encode()
            if "solana" in url:
                method = json.loads(body)["method"]
                if method == "getTokenSupply":
                    return json.dumps({"result": {"value": {"uiAmountString": "100"}}}).encode()
                return json.dumps({"result": {"value": [{"uiAmountString": "30"}]}}).encode()
            raise AssertionError(url)

        m = sources.refresh({"PENGU": {"coingecko_id": "pudgy-penguins", "okx_spot": "PENGU-USDT", "chain": "solana", "mint": "x"}},
                            NOW, data, fetch=fake, pause=0)
        self.assertTrue(all(v["status"] == "ok" for v in m.values()), {k: v["error"] for k, v in m.items() if v["status"] != "ok"})
        self.assertEqual(len(sources.load_fred(data)["DGS10"]), 2)
        self.assertEqual(len(sources.load_btc(data)[0]), 1200)
        self.assertEqual(len(sources.load_coingecko_daily("pudgy-penguins", data)["price"]), 40)
        self.assertEqual(json.loads((data / "solana-holders.json").read_text())["PENGU"]["top1_share"], 0.3)


if __name__ == "__main__":
    unittest.main()
