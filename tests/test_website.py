import json
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree

from oamd.website import render


class WebsiteTests(unittest.TestCase):
    def sample(self, **kw):
        return {
            "id": "claim-1",
            "title": "<Claim & one>",
            "domain": "Graph theory and combinatorics",
            "statement": "A claim",
            "kind": "candidate",
            "status": "verified",
            "published": True,
            "date": "2026-12-18",
            "revision": 1,
            **kw,
        }

    def test_preview_and_production_filter_and_escaping(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            render(
                d / "preview",
                [self.sample(), self.sample(id="../bad"), self.sample(id="draft", published=False)],
                {},
                repo="owner/repo",
            )
            self.assertIn(
                "&lt;Claim &amp; one&gt;", (d / "preview/research/claim-1/index.html").read_text()
            )
            self.assertFalse((d / "preview/research/../bad").exists())
            render(
                d / "prod",
                [
                    self.sample(),
                    self.sample(id="draft", published=False),
                    self.sample(id="repro", kind="reproduction"),
                ],
                {},
                preview=False,
                repo="owner/repo",
            )
            self.assertTrue((d / "prod/research/claim-1/index.html").exists())
            self.assertFalse((d / "prod/research/draft").exists())
            self.assertFalse((d / "prod/research/repro").exists())
            self.assertIn(
                "https://github.com/owner/repo/issues", (d / "prod/about.html").read_text()
            )

    def test_valid_feeds_and_empty_state(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            render(d, [], {})
            ElementTree.parse(d / "rss.xml")
            ElementTree.parse(d / "sitemap.xml")
            self.assertIn("No research entries", (d / "index.html").read_text())
            self.assertEqual(json.loads((d / "catalogue.json").read_text()), [])
            self.assertNotIn('integrity="sha384-"', (d / "index.html").read_text())


if __name__ == "__main__":
    unittest.main()
