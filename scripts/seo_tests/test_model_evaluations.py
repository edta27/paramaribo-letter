"""Public model-evaluation pages: sitemap, canonicals, and plain results. No network."""

from __future__ import annotations

import csv
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PUBLIC = ROOT / "public"
SITE = "https://www.paramariboletter.com"
NS = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}

PAGES = {
    "controller-tail-risk-oos.html": {
        "path": "/controller-tail-risk-oos",
        "needles": (
            "9/9",
            "9 / 9",
            "PENGU crash-week misses",
            "/controller-tail-risk-oos-results.json",
            "/controller-tail-risk-oos-crash-weeks.csv",
            "https://github.com/edta27/paramaribo-letter/blob/main/docs/audits/controller-tail-risk-oos.md",
        ),
    },
    "emily-vulnerability-index-eval.html": {
        "path": "/emily-vulnerability-index-eval",
        "needles": (
            "no published outcome or horizon",
            "0.31",
            "89%",
            "/emily-vulnerability-index-eval-results.json",
            "/emily-vulnerability-index-eval-scores.csv",
            "https://github.com/edta27/paramaribo-letter/blob/main/docs/audits/emily-vulnerability-index-eval.md",
        ),
    },
}


def html_tag(html: str, pattern: str) -> str | None:
    import re

    match = re.search(pattern, html, re.IGNORECASE)
    return match.group(1) if match else None


class ModelEvaluationPageTests(unittest.TestCase):
    def test_pages_are_static_canonical_and_report_unfavourable_results(self):
        for rel, spec in PAGES.items():
            html = (PUBLIC / rel).read_text(encoding="utf-8")
            canonical = f"{SITE}{spec['path']}"
            self.assertEqual(
                html_tag(html, r'<link rel="canonical" href="([^"]+)"'),
                canonical,
                rel,
            )
            self.assertEqual(
                html_tag(html, r'property="og:url" content="([^"]+)"'),
                canonical,
                rel,
            )
            self.assertNotIn("vercel.app", html)
            self.assertNotIn('name="robots" content="noindex"', html)
            self.assertIn("<h1>", html)
            self.assertIn("<table>", html)
            for needle in spec["needles"]:
                self.assertIn(needle, html, f"{rel} missing {needle}")

    def test_sitemap_lists_evaluation_pages_with_canonical_host(self):
        tree = ET.parse(PUBLIC / "sitemap.xml")
        by_loc = {}
        for url in tree.findall("s:url", NS):
            loc = url.find("s:loc", NS).text or ""
            lastmod = url.find("s:lastmod", NS)
            by_loc[loc] = lastmod.text if lastmod is not None else None
        for spec in PAGES.values():
            loc = f"{SITE}{spec['path']}"
            self.assertIn(loc, by_loc)
            self.assertTrue(by_loc[loc], loc)
        self.assertNotIn(f"{SITE}/controller-tail-risk-oos-results.json", by_loc)
        self.assertNotIn(f"{SITE}/emily-vulnerability-index-eval-results.json", by_loc)

    def test_existing_research_pages_link_to_the_evaluations(self):
        fi = (PUBLIC / "forecast-intelligence.html").read_text(encoding="utf-8")
        emily = (PUBLIC / "emily.html").read_text(encoding="utf-8")
        audit = (PUBLIC / "btc-pengu-forecast-audit.html").read_text(encoding="utf-8")
        data = (PUBLIC / "research-data.html").read_text(encoding="utf-8")
        self.assertIn('href="/controller-tail-risk-oos"', fi)
        self.assertIn('href="/emily-vulnerability-index-eval"', fi)
        self.assertIn('href="/emily-vulnerability-index-eval"', emily)
        self.assertIn('href="/controller-tail-risk-oos"', audit)
        self.assertIn("/controller-tail-risk-oos", data)
        self.assertIn("/emily-vulnerability-index-eval", data)
        llms = (PUBLIC / "llms.txt").read_text(encoding="utf-8")
        full = (PUBLIC / "llms-full.txt").read_text(encoding="utf-8")
        for path in ("/controller-tail-risk-oos", "/emily-vulnerability-index-eval"):
            self.assertIn(f"{SITE}{path}", llms)
            self.assertIn(f"{SITE}{path}", full)

    def test_emily_csv_includes_constant_base_rate_brier(self):
        path = PUBLIC / "emily-vulnerability-index-eval-scores.csv"
        with path.open(encoding="utf-8", newline="") as fh:
            rows = list(csv.DictReader(fh))
        base = [row for row in rows if row["score"] == "constant_base_rate"]
        self.assertGreaterEqual(len(base), 1)
        for row in base:
            self.assertTrue(row["brier"], row)
            float(row["brier"])


if __name__ == "__main__":
    unittest.main()
