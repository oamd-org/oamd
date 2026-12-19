import os
import tempfile
import unittest
from pathlib import Path

from oamd.tree import check_tree


class Tree(unittest.TestCase):
    def test_exact_flat_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "root"
            root.mkdir()
            outside = base / "other"
            outside.write_bytes(b"approved")
            path = root / "proof"
            expected = {"proof": b"approved"}
            path.write_bytes(b"approved")
            self.assertIsNone(check_tree(root, expected))
            link = base / "link"
            link.symlink_to(root)
            for invalid in (link, outside, base / "missing"):
                with self.assertRaises(ValueError):
                    check_tree(invalid, expected)
            (root / "extra").write_bytes(b"x")
            with self.assertRaises(ValueError):
                check_tree(root, expected)
            (root / "extra").unlink()
            path.unlink()
            with self.assertRaises(ValueError):
                check_tree(root, expected)
            for make in (lambda: path.write_bytes(b"approved!"),
                         lambda: path.write_bytes(b"approve"),
                         lambda: path.write_bytes(b"modified"),
                         lambda: path.symlink_to(outside),
                         lambda: path.hardlink_to(outside),
                         lambda: os.mkfifo(path)):
                make()
                with self.assertRaises(ValueError):
                    check_tree(root, expected)
                path.unlink()
            path.mkdir()
            with self.assertRaises(ValueError):
                check_tree(root, expected)
            self.assertEqual(outside.read_bytes(), b"approved")
