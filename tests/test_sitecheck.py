from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from oamd.sitecheck import check_site


class LinkChecks(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.site = Path(tmp.name)
        self.page = self.site / "index.html"
        self.page.write_text("")

    def test_static_paths(self):
        (self.site / "math").mkdir()
        (self.site / "math/index.html").write_text('<a href="../index.html#title">Back</a>')
        (self.site / "λ.txt").touch()
        urls = [
            "math/",
            "/math/",
            "https://example.org",
            "mailto:test@example.org",
            "%CE%BB.txt?x=1",
            "",
            "#local",
        ]
        self.page.write_text("".join(f'<a href="{url}">Link</a>' for url in urls))
        self.assertEqual(check_site(self.site), len(urls) + 1)

    def test_invalid(self):
        for url in [
            "//bad",
            "%2f%2fbad",
            "%5c",
            "javascript:x",
            "https:broken",
            "missing.pdf",
            "%2E%2e/index.html",
            "%00",
            "%ff",
            "http://bad",
        ]:
            with self.subTest(url=url), self.assertRaises(ValueError):
                self.page.write_text(f'<img src="{url}">')
                check_site(self.site)
        self.page.write_text("")
        (self.site / "outside").symlink_to(self.site.parent)
        with self.assertRaises(ValueError):
            check_site(self.site)
