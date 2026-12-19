import os
import tempfile
import unittest
from pathlib import Path

from oamd.tree import check_tree


class Tree(unittest.TestCase):
    def test_nested_paths_and_substitutions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "preview"
            base = root / "research" / "sample"
            base.mkdir(parents=True)
            file = base / "proof"
            file.write_bytes(b"Lean")
            (root / "index.html").write_bytes(b"index")
            paths = {"research/sample/proof": b"Lean", "index.html": b"index"}
            check_tree(root, paths)
            for wrong in ({}, [], {"a": "b"}, {"a/b": b"x", "a": b"y"},
                          {"a": b"y", "a/b": b"x"}, *({x: b""} for x in
                          (None, "", "/a", "a/", "a//b", "a/.", "../b", "a\\b", "a\0"))):
                with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                    check_tree(root, wrong)
            extra = base / "hidden"
            extra.mkdir()
            with self.assertRaises(ValueError):
                check_tree(root, paths)
            extra.rmdir()
            for make in (lambda: file.write_bytes(b"lean"), lambda: os.mkfifo(file),
                         lambda: file.symlink_to(root / "index.html"),
                         lambda: file.hardlink_to(root / "index.html")):
                file.unlink()
                make()
                with self.assertRaises(ValueError):
                    check_tree(root, paths)
            file.unlink()
            file.write_bytes(b"Lean")
            moved = base.rename(Path(tmp) / "external")
            base.symlink_to(moved)
            with self.assertRaises(ValueError):
                check_tree(root, paths)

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
