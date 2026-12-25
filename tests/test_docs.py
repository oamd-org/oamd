"""Keep the documentation true: links, commands, version numbers and pictures."""

import contextlib
import importlib.util
import io
import re
import shlex
import tomllib
import unittest
import xml.etree.ElementTree as ET

from oamd import __version__, commands
from oamd.discovery import ROOT

PAGES = sorted([*ROOT.glob("*.md"), *ROOT.glob("docs/*.md"), *ROOT.glob(".github/**/*.md")])
IMAGES = ROOT / "docs/images"


def anchors(page):
    """Heading anchors, spelled the way GitHub does."""
    text = re.sub(r"(?ms)^(```|~~~).*?^\1", "", page.read_text())
    heads = re.findall(r"(?m)^#+ (.+)$", text)
    return {
        re.sub(r"[^\w\- ]", "", re.sub(r"\]\([^)]*\)", "", h).lower()).replace(" ", "-")
        for h in heads
    }


class Documentation(unittest.TestCase):
    def test_internal_links(self):
        for page in PAGES:
            text = page.read_text()
            links = re.findall(r"\]\(([^)\s]+)\)", text) + re.findall(
                r'(?:src|srcset)="([^"]+)"', text
            )
            for link in links:
                if link.startswith(("https://", "http://")):
                    continue
                with self.subTest(page=page.name, link=link):
                    path, _, anchor = link.partition("#")
                    target = (page.parent / path).resolve() if path else page
                    self.assertTrue(target.exists())
                    if anchor:
                        self.assertIn(anchor, anchors(target))

    def test_every_page_is_in_the_index(self):
        index = (ROOT / "docs/README.md").read_text()
        for page in ROOT.glob("docs/*.md"):
            if page.name != "README.md":
                self.assertIn(f"]({page.name})", index)

    def test_commands_exist(self):
        """Every bin/oamd line in a code block must be accepted by the real parser."""
        seen = 0
        for page in PAGES:
            for block in re.findall(r"(?ms)^(?:```|~~~)\w*\n(.*?)^(?:```|~~~)", page.read_text()):
                for line in re.findall(r"(?m)^(?:\$ )?bin/oamd\b(.*)$", block.replace("\\\n", " ")):
                    words = shlex.split(re.split(r" [<>|] ?| #", line)[0])
                    with self.subTest(page=page.name, line=line):
                        out = io.StringIO()
                        with contextlib.redirect_stderr(out), contextlib.redirect_stdout(out):
                            try:
                                commands.parse(words)
                            except SystemExit as stop:
                                self.assertEqual(stop.code, 0, out.getvalue())
                    seen += 1
        self.assertGreater(seen, 20)

    def test_no_placeholder_is_left(self):
        for page in PAGES:
            with self.subTest(page=page.name):
                self.assertNotIn("@@", page.read_text())

    def test_named_commands_exist(self):
        for page in PAGES:
            if page.name == "CHANGELOG.md":
                continue
            for name in re.findall(r"bin/oamd ([a-z][a-z-]+)", page.read_text()):
                with self.subTest(page=page.name, name=name):
                    self.assertIn(name, {*commands.COMMANDS, "recheck-edition"})

    def test_one_version_everywhere(self):
        project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
        self.assertEqual(project["version"], __version__)
        self.assertIn(f"\nversion: {__version__}\n", (ROOT / "CITATION.cff").read_text())
        self.assertIn(f"version {__version__}, an early release", (ROOT / "README.md").read_text())
        latest = re.search(r"(?m)^## (\S+)", (ROOT / "CHANGELOG.md").read_text())[1]
        self.assertEqual(latest, __version__)

    def test_pictures_are_current_and_self_contained(self):
        spec = importlib.util.spec_from_file_location("pictures", IMAGES / "make.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        drawn = module.pictures()
        self.assertEqual(set(drawn), {path.name for path in IMAGES.glob("*.svg")})
        for name, data in drawn.items():
            with self.subTest(name=name):
                current = (IMAGES / name).read_text() == data
                self.assertTrue(current, "run python docs/images/make.py")
                tags = {element.tag.rpartition("}")[2] for element in ET.fromstring(data).iter()}
                self.assertFalse(tags & {"script", "foreignObject", "image", "use", "style"})
                links = re.findall(r'(?:href|src)=|url\((?!#)|@import', data)
                self.assertEqual(links, [])
                self.assertIn("<title", data)


if __name__ == "__main__":
    unittest.main()
