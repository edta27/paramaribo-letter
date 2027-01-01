"""README, llms.txt, and public research-data documentation checks. No network."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[2]
PUBLIC = ROOT / "public"
SITE = "https://www.paramariboletter.com"
CATALOG = PUBLIC / "catalog.json"
SITEMAP_NS = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}


def sitemap_lastmod_for(loc: str) -> str | None:
    tree = ET.parse(PUBLIC / "sitemap.xml")
    for url in tree.findall("s:url", SITEMAP_NS):
        found = url.find("s:loc", SITEMAP_NS)
        lastmod = url.find("s:lastmod", SITEMAP_NS)
        if found is not None and found.text == loc:
            return lastmod.text if lastmod is not None else None
    return None


DOCUMENTED_ENDPOINTS = (
    "/catalog.json",
    "/forecast-intelligence.json",
    "/forecast-ledger.json",
    "/editorial-forecast-ledger.json",
    "/editorial-forecast-legacy-register.json",
    "/emily-history.json",
    "/charts/catalog.json",
    "/charts/atlas.json",
    "/charts/packs/2026-12-25-the-fifty-thousand-wick-printed.json",
    "/cases/catalog.json",
    "/cases/1972-sees-candies.json",
    "/issues/2026-12-25-the-fifty-thousand-wick-printed.json",
    "/feed.xml",
    "/sitemap.xml",
    "/robots.txt",
    "/llms.txt",
    "/llms-full.txt",
    "/controller-tail-risk-oos-results.json",
    "/emily-vulnerability-index-eval-results.json",
    "/controller-tail-risk-oos-crash-weeks.csv",
    "/controller-tail-risk-oos-weekly-scores.csv",
    "/controller-tail-risk-oos-controller-horizons.csv",
    "/emily-vulnerability-index-eval-scores.csv",
)


def catalog_sha256() -> str:
    return hashlib.sha256(CATALOG.read_bytes()).hexdigest()


def markdown_links(text: str) -> list[str]:
    return re.findall(r"\[[^\]]+\]\((https://[^)]+)\)", text)


def readme_verify_commands() -> list[str]:
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    match = re.search(
        r"## Verify ledger hash chains locally\n(.*?)(?:\n## |\Z)",
        text,
        re.S,
    )
    if not match:
        raise AssertionError("README.md is missing 'Verify ledger hash chains locally'")
    fences = re.findall(r"```bash\n(.*?)```", match.group(1), re.S)
    commands = []
    for fence in fences:
        cmd = fence.strip()
        if cmd:
            commands.append(cmd)
    return commands


class LlmsTxtTests(unittest.TestCase):
    def test_llms_txt_has_required_sections_and_canonical_urls(self):
        text = (PUBLIC / "llms.txt").read_text(encoding="utf-8")
        self.assertTrue(text.startswith("# The Paramaribo Letter\n"))
        self.assertIn("\n> ", text)
        for heading in ("## Pages", "## Latest issues", "## Machine-readable data"):
            self.assertIn(heading, text)
        for path in (
            "/",
            "/agents",
            "/forecast-intelligence",
            "/btc-pengu-forecast-audit",
            "/controller-tail-risk-oos",
            "/emily-vulnerability-index-eval",
            "/research-data",
            "/controller-tail-risk-oos-results.json",
            "/emily-vulnerability-index-eval-results.json",
            "/catalog.json",
            "/forecast-ledger.json",
            "/feed.xml",
        ):
            url = f"{SITE}/" if path == "/" else f"{SITE}{path}"
            self.assertIn(url, text)
        self.assertNotIn("vercel.app", text)
        self.assertNotIn("http://", text)
        for url in markdown_links(text):
            parsed = urlparse(url)
            self.assertEqual(parsed.scheme, "https", url)
            self.assertEqual(parsed.netloc, "www.paramariboletter.com", url)

    def test_llms_txt_includes_latest_catalog_issue(self):
        catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
        latest = catalog[0]
        text = (PUBLIC / "llms.txt").read_text(encoding="utf-8")
        self.assertIn(f"{SITE}/issue?id={latest['id']}", text)
        self.assertIn(latest["title"], text)
        full = (PUBLIC / "llms-full.txt").read_text(encoding="utf-8")
        self.assertIn(f"{SITE}/issue?id={latest['id']}", full)
        self.assertNotIn("vercel.app", full)

    def test_build_feeds_reads_catalog_and_does_not_write_it(self):
        sys.path.insert(0, str(ROOT / "scripts"))
        import build_feeds

        research_loc = f"{SITE}/research-data"
        previous = build_feeds.existing_sitemap_lastmods()
        expected = build_feeds.newest_day(
            build_feeds.page_lastmod("public/research-data.html"),
            previous.get(research_loc),
        )
        before = catalog_sha256()
        proc = subprocess.run(
            ["python3", str(ROOT / "scripts" / "build_feeds.py")],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        )
        self.assertEqual(catalog_sha256(), before)
        self.assertIn("llms.txt", proc.stdout)
        sitemap = (PUBLIC / "sitemap.xml").read_text(encoding="utf-8")
        self.assertIn(research_loc, sitemap)
        self.assertIn(f"{SITE}/controller-tail-risk-oos", sitemap)
        self.assertIn(f"{SITE}/emily-vulnerability-index-eval", sitemap)
        lastmod = sitemap_lastmod_for(research_loc)
        self.assertIsNotNone(expected)
        self.assertEqual(lastmod, expected)
        self.assertRegex(lastmod or "", r"^\d{4}-\d{2}-\d{2}$")
        source = (ROOT / "scripts" / "build_feeds.py").read_text(encoding="utf-8")
        self.assertIn("Never writes it", source)
        self.assertNotIn("CATALOG.write_text", source)
        self.assertNotIn("--notify", source)


class ResearchDataDocsTests(unittest.TestCase):
    def test_documented_endpoint_paths_exist_in_public(self):
        docs = (ROOT / "docs" / "research-data.md").read_text(encoding="utf-8")
        page = (PUBLIC / "research-data.html").read_text(encoding="utf-8")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("docs/research-data.md", readme)
        for path in DOCUMENTED_ENDPOINTS:
            self.assertTrue((PUBLIC / path.lstrip("/")).exists(), path)
            self.assertIn(path, docs, path)
            self.assertIn(path, page, path)
        self.assertIn("open item", docs.lower())
        self.assertIn("schema", docs.lower())
        self.assertIn("CC BY 4.0", docs)
        self.assertIn("CC BY 4.0", page)

    def test_research_standards_links_to_research_data(self):
        html = (PUBLIC / "research-standards.html").read_text(encoding="utf-8")
        self.assertIn('href="/research-data"', html)
        self.assertNotIn("vercel.app", html)


class LedgerCountTests(unittest.TestCase):
    def test_data_gap_resolution_does_not_count_as_resolved(self):
        import sys

        sys.path.insert(0, str(ROOT / "scripts"))
        import build_feeds
        import verify_public_ledgers

        records = [
            {"type": "issue", "payload": {"forecast_id": "FI-BTC-1", "asset": "BTC"}},
            {"type": "issue", "payload": {"forecast_id": "FI-PENGU-1", "asset": "PENGU"}},
            {
                "type": "resolution",
                "payload": {"forecast_id": "FI-BTC-1", "status": "data_gap", "outcome": None},
            },
            {
                "type": "resolution",
                "payload": {"forecast_id": "FI-PENGU-1", "outcome": 1},
            },
        ]
        counts = verify_public_ledgers.fi_counts(records)
        self.assertEqual(counts["issued"], 2)
        self.assertEqual(counts["resolved"], 1)
        self.assertEqual(counts["open"], 1)
        self.assertEqual(counts["btc_resolved"], 0)

        latest = build_feeds._latest_resolutions(records)
        self.assertFalse(build_feeds._is_completed_resolution(latest["FI-BTC-1"]))
        self.assertTrue(build_feeds._is_completed_resolution(latest["FI-PENGU-1"]))


class ForecastIntelligenceNoJsTests(unittest.TestCase):
    def test_first_html_has_static_summary(self):
        html = (PUBLIC / "forecast-intelligence.html").read_text(encoding="utf-8")
        self.assertNotIn("Loading the evidence ledger", html)
        self.assertIn("Forecast Intelligence", html)
        self.assertIn("Last updated", html)
        self.assertIn("/forecast-ledger.json", html)
        self.assertIn("/research-data", html)
        fi = json.loads((PUBLIC / "forecast-intelligence.json").read_text(encoding="utf-8"))
        self.assertIn(fi["generated_at"], html)
        ledger = json.loads((PUBLIC / "forecast-ledger.json").read_text(encoding="utf-8"))
        self.assertIn(f"Ledger records: {ledger['entries']}", html)


class ReadmeCommandTests(unittest.TestCase):
    def test_root_readme_exists_and_states_licenses(self):
        self.assertTrue((ROOT / "README.md").exists())
        license_text = (ROOT / "LICENSE").read_text(encoding="utf-8")
        content_license = (ROOT / "LICENSE-CONTENT").read_text(encoding="utf-8")
        self.assertIn("MIT License", license_text)
        self.assertIn("Copyright (c) 2026 The Paramaribo Letter", license_text)
        self.assertIn("CC BY 4.0", content_license)
        self.assertIn("https://creativecommons.org/licenses/by/4.0/legalcode", content_license)
        self.assertIn("public/issues/", content_license)
        self.assertIn("research/", content_license)
        text = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("www.paramariboletter.com", text)
        self.assertIn("MIT License", text)
        self.assertIn("CC BY 4.0", text)
        self.assertIn("Preferred citation", text)
        self.assertNotIn("paramaribo-letter.vercel.app", text)
        self.assertNotIn("License choice is reserved for the owner", text)
        public_readme = (PUBLIC / "README.md").read_text(encoding="utf-8")
        self.assertIn("https://www.paramariboletter.com", public_readme)
        self.assertNotIn("Live site: [paramaribo-letter.vercel.app]", public_readme)

    def test_research_data_and_llms_state_license_and_citation(self):
        docs = (ROOT / "docs" / "research-data.md").read_text(encoding="utf-8")
        page = (PUBLIC / "research-data.html").read_text(encoding="utf-8")
        llms = (PUBLIC / "llms.txt").read_text(encoding="utf-8")
        full = (PUBLIC / "llms-full.txt").read_text(encoding="utf-8")
        for blob in (docs, page, llms, full):
            self.assertIn("CC BY 4.0", blob)
            self.assertIn("The Paramaribo Letter", blob)
        self.assertIn("Preferred citation", docs)
        self.assertIn("creativecommons.org/licenses/by/4.0/", page)
        self.assertIn('"license": "https://creativecommons.org/licenses/by/4.0/"', page)
        self.assertIn("Preferred citation for an issue", page)
        self.assertIn('href="/LICENSE.txt"', page)
        self.assertIn('href="/LICENSE-CONTENT.txt"', page)
        self.assertTrue((PUBLIC / "LICENSE.txt").exists())
        self.assertTrue((PUBLIC / "LICENSE-CONTENT.txt").exists())
        self.assertEqual((PUBLIC / "LICENSE.txt").read_text(encoding="utf-8"), (ROOT / "LICENSE").read_text(encoding="utf-8"))
        self.assertEqual((PUBLIC / "LICENSE-CONTENT.txt").read_text(encoding="utf-8"), (ROOT / "LICENSE-CONTENT").read_text(encoding="utf-8"))
        self.assertIn("License:", llms)
        self.assertIn("License:", full)
        for rel in (
            "forecast-intelligence.json",
            "forecast-ledger.json",
            "editorial-forecast-ledger.json",
            "editorial-forecast-legacy-register.json",
        ):
            data = json.loads((PUBLIC / rel).read_text(encoding="utf-8"))
            self.assertEqual(data.get("license"), "CC-BY-4.0", rel)
        catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
        self.assertIsInstance(catalog, list)
        self.assertNotIn("license", catalog[0])

    def test_readme_hash_verification_commands_run(self):
        commands = readme_verify_commands()
        self.assertGreaterEqual(len(commands), 1)
        for command in commands:
            proc = subprocess.run(
                ["bash", "-lc", command],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, f"{command}\n{proc.stdout}\n{proc.stderr}")
            combined = proc.stdout + proc.stderr
            self.assertTrue(combined.strip(), command)


if __name__ == "__main__":
    unittest.main()
