"""Existing Paramaribo Letter functionality must keep working after the Forecast Intelligence change."""

import csv
import json
import py_compile
import subprocess
import unittest
from pathlib import Path

from forecast_intelligence.common import LEDGER_PATH, ROOT

UNTOUCHED = [
    ".github/workflows/emily-daily.yml", ".github/workflows/equity-desk.yml", ".github/workflows/notify-subscribers.yml",
    ".github/workflows/rebuild-site.yml", "scripts/update_emily.py", "scripts/build_chart_atlas.py", "middleware.js",
    "vercel.json", "api/subscribe.js", "api/unsubscribe.js", "api/notify.js", "research/forecast-ledger.csv",
]


def git(*args: str) -> str | None:
    try:
        return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return None


class SiteRegressionTests(unittest.TestCase):
    def test_config_files_parse(self):
        for rel in ("vercel.json", "public/vercel.json", "package.json"):
            json.loads((ROOT / rel).read_text())
        self.assertEqual(json.loads((ROOT / "vercel.json").read_text())["outputDirectory"], "public")

    def test_python_scripts_compile(self):
        for path in (ROOT / "scripts").glob("*.py"):
            py_compile.compile(str(path), doraise=True)

    def test_existing_emily_logic_still_runs(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("update_emily", ROOT / "scripts" / "update_emily.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        score, regime, _ = mod.rotation_score({"breadth": 62.5, "median_excess": 2.3, "eth_excess": 1.6, "tone": 0, "dominance": 52.3}, None)
        self.assertTrue(0 <= score <= 100)
        self.assertIsInstance(regime, str)

    def test_existing_files_untouched_against_main(self):
        if git("rev-parse", "--verify", "origin/main") is None:
            self.skipTest("origin/main not available")
        for rel in UNTOUCHED:
            base = git("show", f"origin/main:{rel}")
            if base is None:
                continue
            self.assertEqual((ROOT / rel).read_text(), base, f"{rel} changed")

    def test_legacy_ledger_is_intact(self):
        with (ROOT / "research" / "forecast-ledger.csv").open() as fh:
            rows = list(csv.DictReader(fh))
        self.assertGreaterEqual(len(rows), 26)
        self.assertEqual(rows[0]["forecast_id"], "IR-2026-08-19A")

    def test_permanent_ledger_only_grows(self):
        if not LEDGER_PATH.exists():
            return
        committed = git("show", f"HEAD:{LEDGER_PATH.relative_to(ROOT)}")
        if committed is None:
            return
        self.assertTrue(LEDGER_PATH.read_text().startswith(committed), "ledger lines were edited or removed")

    def test_pages_reference_existing_assets(self):
        for page, assets in (("forecast-intelligence.html", ["/fi-stress.js", "/forecast-intelligence.js", "/shell.js", "/styles.css"]),
                             ("emily.html", ["/emily-live.js", "/emily.js", "/shell.js", "/subscribe.js"])):
            html = (ROOT / "public" / page).read_text()
            for a in assets:
                self.assertIn(a, html)
                self.assertTrue((ROOT / "public" / a.lstrip("/")).exists(), a)

    def test_published_data_file_is_strict_json(self):
        path = ROOT / "public" / "forecast-intelligence.json"
        if not path.exists():
            self.skipTest("not built yet")
        text = path.read_text()
        self.assertNotIn("NaN", text)
        data = json.loads(text)
        for key in ("executive", "regimes", "liquidity", "forecasts", "challenger", "ledger", "evidence", "rules"):
            self.assertIn(key, data)


if __name__ == "__main__":
    unittest.main()
