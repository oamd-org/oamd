"""Exercise immutable local Git tags with temporary nonresearch bytes."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from oamd import shadow, snapshots


class ShadowTests(unittest.TestCase):
    def test_retain_revision_on_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "archive"
            inputs = {"paper/note.txt": b"local git test"}
            first = shadow._install(folder, "records", inputs)
            self.assertEqual(shadow._install(folder, "records", inputs), first)
            with self.assertRaisesRegex(ValueError, "immutable"):
                shadow._install(folder, "records", {"paper/note.txt": b"other"})
            self.assertEqual(shadow._read(folder, "records"), (first, inputs))

    def test_moved_tag_blocks_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "archive"
            tag = "private-study-test"
            inputs = {"paper.pdf": b"local test"}
            shadow._install(folder, "records", inputs, tag)
            shadow._git(folder, "commit", "--allow-empty", "-m", "other")
            with self.assertRaisesRegex(ValueError, "diverged"):
                shadow._install(folder, "records", inputs, tag)

    def test_shadow_rejects_missing_or_candidate_entries(self):
        with tempfile.TemporaryDirectory() as tmp:
            site = Path(tmp) / "site"
            site.mkdir()
            (site / "catalogue.json").write_text("[]")
            with self.assertRaisesRegex(ValueError, "five"):
                shadow.rehearse(Path(tmp))
            (site / "index.html").write_text("test only")
            (site / "catalogue.json").write_text('[{"id":"OAMD-2026-0001","revision":1}]')
            with self.assertRaisesRegex(ValueError, "ineligible"), patch("oamd.github._API") as api:
                snapshots.split(site, [dict(id="OAMD-2026-0001", revision=1)], "test", shadow=True)
            api.assert_not_called()
