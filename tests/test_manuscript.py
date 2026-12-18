import json
import tempfile
import unittest
from pathlib import Path

from oamd.manuscript import build_package

ITEM = {
    "id": "sum-demo",
    "title": "A draft on finite sums (demo)",
    "domain": "Arithmetic",
    "statement": "For all natural n, n + 0 = n.",
    "lean_statement": "∀ n : Nat, n + 0 = n",
    "derivation": "By the recursive definition of addition.",
    "motivation": "Exercise the proof pipeline.",
    "limitations": "Natural numbers only.",
    "reference": "Addition",
    "url": "https://example.org/addition",
    "novelty": "An established elementary identity.",
    "kind": "reproduction",
    "revision": 1,
    "date": "2026-12-18",
    "model": "test-model",
}


class ManuscriptTests(unittest.TestCase):
    def test_verified_package(self):
        report = {"status": "verified", "reason": "Successful check", "axioms": []}
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "item"
            build_package(dest, ITEM, report)
            expected = {
                "metadata.json",
                "README.md",
                "paper/main.tex",
                "paper/main.pdf",
                "paper/main.html",
                "paper/references.bib",
                "derivations/README.md",
                "theorem_mapping.md",
                "novelty_assessment.md",
                "AI_DISCLOSURE.md",
                "CITATION.cff",
                "LICENSE",
                "tests/README.md",
            }
            self.assertTrue(all((dest / name).is_file() for name in expected))
            metadata = json.loads((dest / "metadata.json").read_text())
            self.assertEqual(metadata["item"], ITEM)
            self.assertEqual(metadata["verification"], report)
            self.assertEqual(metadata["release_status"], "draft")
            self.assertIn(ITEM["lean_statement"], (dest / "theorem_mapping.md").read_text())
            self.assertIn("Reproduction exercise", (dest / "novelty_assessment.md").read_text())
            pdf = (dest / "paper/main.pdf").read_bytes()
            self.assertTrue(pdf.startswith(b"%PDF-1.4"))
            self.assertIn(b"Successful check", pdf)
            offset = int(pdf.split(b"startxref\n")[-1].splitlines()[0])
            self.assertEqual(pdf[offset : offset + 4], b"xref")
            self.assertTrue(pdf.endswith(b"%%EOF\n"))

    def test_failed_or_blocked_package_remains_draft(self):
        item = {
            **ITEM,
            "kind": "candidate",
            "statement": "<x> & 100% # \\\\",
            "derivation": "A long argument. " * 500,
        }
        for status in ("failed", "blocked"):
            with self.subTest(status=status), tempfile.TemporaryDirectory() as tmp:
                dest = Path(tmp)
                build_package(
                    dest,
                    item,
                    {
                        "status": status,
                        "reason": "Missing verifier",
                        "axioms": ["example.axiom"],
                    },
                )
                html = (dest / "paper/main.html").read_text()
                tex = (dest / "paper/main.tex").read_text()
                pdf = (dest / "paper/main.pdf").read_bytes()
                self.assertIn("remains unverified", html)
                self.assertIn("example.axiom", html)
                self.assertIn("&lt;x&gt; &amp; 100%", html)
                self.assertIn(r"\textless{}x\textgreater{} \& 100\%", tex)
                self.assertGreater(pdf.count(b"/Type /Page "), 1)
                self.assertIn(b"DRAFT - Page", pdf)


if __name__ == "__main__":
    unittest.main()
