"""Sitemap, robots, and canonical-tag checks. No network."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[2]
PUBLIC = ROOT / "public"
SITE = "https://www.paramariboletter.com"
NS = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}

REQUIRED_PATHS = (
    "/",
    "/agents",
    "/charts",
    "/forecast-intelligence",
    "/btc-pengu-forecast-audit",
    "/controller-tail-risk-oos",
    "/emily-vulnerability-index-eval",
    "/research-standards",
    "/research-data",
    "/market-data-downloader",
    "/cases",
    "/emily",
    "/desk",
    "/topics",
)

PAGE_CANONICALS = {
    "index.html": f"{SITE}/",
    "agents.html": f"{SITE}/agents",
    "charts.html": f"{SITE}/charts",
    "forecast-intelligence.html": f"{SITE}/forecast-intelligence",
    "btc-pengu-forecast-audit.html": f"{SITE}/btc-pengu-forecast-audit",
    "controller-tail-risk-oos.html": f"{SITE}/controller-tail-risk-oos",
    "emily-vulnerability-index-eval.html": f"{SITE}/emily-vulnerability-index-eval",
    "research-standards.html": f"{SITE}/research-standards",
    "research-data.html": f"{SITE}/research-data",
    "market-data-downloader.html": f"{SITE}/market-data-downloader",
    "cases.html": f"{SITE}/cases",
    "emily.html": f"{SITE}/emily",
    "desk/index.html": f"{SITE}/desk",
    "topics/index.html": f"{SITE}/topics",
}


def sitemap_locs() -> list[str]:
    tree = ET.parse(PUBLIC / "sitemap.xml")
    return [node.text or "" for node in tree.findall(".//s:loc", NS)]


def html_tag(html: str, pattern: str) -> str | None:
    import re

    match = re.search(pattern, html, re.IGNORECASE)
    return match.group(1) if match else None


class SitemapTests(unittest.TestCase):
    def test_sitemap_is_valid_xml_on_canonical_host(self):
        tree = ET.parse(PUBLIC / "sitemap.xml")
        root = tree.getroot()
        self.assertTrue(root.tag.endswith("urlset"))
        locs = sitemap_locs()
        self.assertGreaterEqual(len(locs), 60)
        self.assertEqual(len(locs), len(set(locs)))
        for loc in locs:
            parsed = urlparse(loc)
            self.assertEqual(parsed.scheme, "https", loc)
            self.assertEqual(parsed.netloc, "www.paramariboletter.com", loc)
            self.assertFalse(loc.endswith(".json"), loc)

    def test_sitemap_includes_every_catalog_issue_and_research_page(self):
        locs = set(sitemap_locs())
        catalog = json.loads((PUBLIC / "catalog.json").read_text())
        self.assertGreaterEqual(len(catalog), 40)
        for issue in catalog:
            self.assertIn(f"{SITE}/issue?id={issue['id']}", locs)
        for path in REQUIRED_PATHS:
            loc = f"{SITE}/" if path == "/" else f"{SITE}{path}"
            self.assertIn(loc, locs)
        cases = json.loads((PUBLIC / "cases" / "catalog.json").read_text())
        for case in cases:
            self.assertIn(f"{SITE}/case?id={case['id']}", locs)

    def test_sitemap_lastmod_present_for_issues_and_audit(self):
        tree = ET.parse(PUBLIC / "sitemap.xml")
        by_loc = {}
        for url in tree.findall("s:url", NS):
            loc = (url.find("s:loc", NS).text or "")
            lastmod = url.find("s:lastmod", NS)
            by_loc[loc] = lastmod.text if lastmod is not None else None
        catalog = json.loads((PUBLIC / "catalog.json").read_text())
        latest = catalog[0]
        self.assertEqual(by_loc[f"{SITE}/issue?id={latest['id']}"], latest["date"])
        self.assertTrue(by_loc[f"{SITE}/btc-pengu-forecast-audit"])
        self.assertTrue(by_loc[f"{SITE}/controller-tail-risk-oos"])
        self.assertTrue(by_loc[f"{SITE}/emily-vulnerability-index-eval"])
        self.assertTrue(by_loc[f"{SITE}/forecast-intelligence"])

    def test_git_lastmod_uses_file_history_and_ignores_shallow_head_dates(self):
        sys.path.insert(0, str(ROOT / "scripts"))
        import build_feeds

        rel = "public/research-data.html"
        if build_feeds.git_history_is_shallow():
            self.assertIsNone(build_feeds.git_lastmod(rel))
        else:
            expected = subprocess.check_output(
                ["git", "-C", str(ROOT), "log", "-1", "--format=%cs", "--", rel],
                text=True,
            ).strip()
            self.assertEqual(build_feeds.git_lastmod(rel), expected)

        tmp = Path(tempfile.mkdtemp())
        try:
            shallow = tmp / "repo"
            subprocess.check_call(
                ["git", "clone", "--depth", "1", f"file://{ROOT}", str(shallow)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            naive = subprocess.check_output(
                ["git", "-C", str(shallow), "log", "-1", "--format=%cs", "--", rel],
                text=True,
            ).strip()
            head_day = subprocess.check_output(
                ["git", "-C", str(shallow), "log", "-1", "--format=%cs"],
                text=True,
            ).strip()
            self.assertEqual(naive, head_day)
            original_root = build_feeds.ROOT
            try:
                build_feeds.ROOT = shallow
                self.assertTrue(build_feeds.git_history_is_shallow())
                self.assertIsNone(build_feeds.git_lastmod(rel))
            finally:
                build_feeds.ROOT = original_root
        finally:
            shutil.rmtree(tmp)

    def test_json_exports_are_linked_from_forecast_intelligence_html(self):
        html = (PUBLIC / "forecast-intelligence.html").read_text()
        self.assertIn('href="/forecast-intelligence.json"', html)
        self.assertIn('href="/forecast-ledger.json"', html)
        self.assertNotIn("/forecast-ledger.json", "".join(sitemap_locs()))
        self.assertNotIn("/forecast-intelligence.json", "".join(sitemap_locs()))


class RobotsTests(unittest.TestCase):
    def test_robots_references_canonical_sitemap_and_allows_research(self):
        robots = (PUBLIC / "robots.txt").read_text()
        self.assertIn(f"Sitemap: {SITE}/sitemap.xml", robots)
        self.assertIn("Allow: /", robots)
        self.assertNotIn("Disallow: /issue?", robots)
        self.assertNotIn("Disallow: /btc-pengu-forecast-audit", robots)
        self.assertNotIn("Disallow: /controller-tail-risk-oos", robots)
        self.assertNotIn("Disallow: /emily-vulnerability-index-eval", robots)
        self.assertNotIn("Disallow: /agents", robots)
        self.assertIn("Disallow: /issue-pages/", robots)


class CanonicalTagTests(unittest.TestCase):
    def _assert_page(self, rel: str, canonical: str) -> None:
        html = (PUBLIC / rel).read_text()
        found = html_tag(html, r'<link rel="canonical" href="([^"]+)"')
        self.assertEqual(found, canonical, rel)
        og = html_tag(html, r'property="og:url" content="([^"]+)"')
        self.assertEqual(og, canonical, f"{rel} og:url")
        self.assertNotIn("vercel.app", html)
        self.assertNotIn('name="robots" content="noindex"', html)

    def test_static_page_types_emit_matching_canonical_and_og_url(self):
        for rel, canonical in PAGE_CANONICALS.items():
            self._assert_page(rel, canonical)

    def test_issue_and_case_pages_canonicalize_to_query_urls(self):
        catalog = json.loads((PUBLIC / "catalog.json").read_text())
        latest = catalog[0]["id"]
        self._assert_page(
            f"issue-pages/{latest}.html",
            f"{SITE}/issue?id={latest}",
        )
        self._assert_page(
            "case-pages/1972-sees-candies.html",
            f"{SITE}/case?id=1972-sees-candies",
        )

    def test_topic_hubs_have_canonical_www_urls(self):
        for path in (PUBLIC / "topics").glob("*.html"):
            html = path.read_text()
            canonical = html_tag(html, r'<link rel="canonical" href="([^"]+)"')
            self.assertIsNotNone(canonical, path.name)
            self.assertTrue(canonical.startswith(SITE + "/topics"), canonical)
            og = html_tag(html, r'property="og:url" content="([^"]+)"')
            self.assertEqual(og, canonical, path.name)

    def test_shell_issue_and_case_templates_are_noindex(self):
        for rel in ("issue.html", "case.html", "404.html"):
            html = (PUBLIC / rel).read_text()
            self.assertIn('name="robots" content="noindex"', html, rel)


class GeneratorSafetyTests(unittest.TestCase):
    def test_rebuild_keeps_host_policy_in_generated_middleware(self):
        source = (ROOT / "scripts" / "render_issue_html.py").read_text()
        self.assertIn("seo-host.mjs", source)
        self.assertIn('matcher: ["/((?!_vercel/).*)"]', source)
        middleware = (ROOT / "middleware.js").read_text()
        self.assertIn('from "./seo-host.mjs"', middleware)
        self.assertIn("2026-12-25-the-fifty-thousand-wick-printed", middleware)

    def test_build_feeds_reads_catalog_and_does_not_write_it(self):
        source = (ROOT / "scripts" / "build_feeds.py").read_text()
        self.assertIn("Never writes it", source)
        self.assertNotIn("CATALOG.write_text", source)
        self.assertNotIn("--notify", source)

    def test_notification_defaults_use_canonical_host(self):
        script = (ROOT / "scripts" / "notify_subscribers.py").read_text()
        workflow = (ROOT / ".github" / "workflows" / "notify-subscribers.yml").read_text()
        notify_api = (ROOT / "public" / "api" / "notify.js").read_text()
        self.assertIn('DEFAULT_SITE = "https://www.paramariboletter.com"', script)
        self.assertNotIn("paramaribo-letter.vercel.app", script)
        self.assertIn("https://www.paramariboletter.com", workflow)
        self.assertNotIn("SITE_URL:-https://paramaribo-letter.vercel.app", workflow)
        self.assertIn('process.env.SITE_URL || "https://www.paramariboletter.com"', notify_api)

    def test_host_redirects_exempt_api_routes(self):
        config = json.loads((ROOT / "vercel.json").read_text())
        host_redirects = [
            rule for rule in config["redirects"]
            if any(item.get("type") == "host" for item in rule.get("has", []))
        ]
        self.assertTrue(host_redirects)
        for rule in host_redirects:
            source = rule["source"]
            if source == "/":
                continue
            self.assertIn("(?!api/)", source, source)
            self.assertNotEqual(source, "/:path*")

    def test_notify_dry_run_posts_to_canonical_api(self):
        import os
        import subprocess

        env = os.environ.copy()
        env.pop("SITE_URL", None)
        env.pop("NOTIFY_SECRET", None)
        proc = subprocess.run(
            ["python3", str(ROOT / "scripts" / "notify_subscribers.py"), "--dry-run"],
            check=True,
            capture_output=True,
            text=True,
            env=env,
            cwd=ROOT,
        )
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["url"], "https://www.paramariboletter.com/api/notify")


if __name__ == "__main__":
    unittest.main()
