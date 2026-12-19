import os
import tempfile
import unittest
from pathlib import Path

from oamd import study
from oamd.receipt import load_verified


class Receipt(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.folder = self.base / "evidence"
        self.folder.mkdir()
        self.data = {"Main.lean": b"a", "study.zip": b"\x00\xff", "doc-2.txt": b"b\n"}
        self.names = set(self.data)
        for k, value in self.data.items():
            (self.folder / k).write_bytes(value)
        self.manifest = study.manifest(self.data)
        (self.folder / "SHA256SUMS").write_bytes(self.manifest)
        self.pin = study.digest(self.manifest)

    def check(self):
        return load_verified(self.folder, self.pin, self.names)

    def test_valid_and_rewritten_manifest(self):
        self.assertEqual(self.check(), self.data)
        self.data["Main.lean"] = b"altered"
        (self.folder / "Main.lean").write_bytes(self.data["Main.lean"])
        with self.assertRaises(ValueError):
            self.check()
        (self.folder / "SHA256SUMS").write_bytes(study.manifest(self.data))
        with self.assertRaises(ValueError):
            self.check()

    def test_invalid_members_and_links(self):
        p = self.folder / "Main.lean"
        other = self.base / "copy"
        other.write_bytes(b"a")
        for kind in ("missing", "empty", "symlink", "hardlink", "fifo", "extra", "directory"):
            with self.subTest(case=kind):
                p.unlink()
                if kind == "empty":
                    p.touch()
                elif kind == "symlink":
                    p.symlink_to(other)
                elif kind == "hardlink":
                    os.link(other, p)
                elif kind == "fifo":
                    os.mkfifo(p)
                elif kind == "extra":
                    p.write_bytes(b"a")
                    (self.folder / "extra").touch()
                elif kind == "directory":
                    p.mkdir()
                with self.assertRaises(ValueError):
                    self.check()
                if kind == "extra":
                    (self.folder / "extra").unlink()
                if kind == "directory":
                    p.rmdir()
                if not p.exists():
                    p.write_bytes(b"a")

    def test_manifest_and_parent_cannot_be_links(self):
        link = self.base / "link"
        link.symlink_to(self.folder, target_is_directory=True)
        with self.assertRaises(ValueError):
            load_verified(link, self.pin, self.names)
        os.link(self.folder / "SHA256SUMS", self.base / "extra")
        with self.assertRaises(ValueError):
            self.check()

    def test_oversized_files_and_total_before_read(self):
        from unittest.mock import patch
        for count, size in ((1, 16*1024**2 + 1), (5, 13*1024**2)):
            with self.subTest(count=count), tempfile.TemporaryDirectory() as tmp:
                folder = Path(tmp)
                names = {f"x{i}" for i in range(count)}
                for name in names:
                    with (folder / name).open("wb") as f:
                        f.truncate(size)
                manifest = study.manifest({k:b"x" for k in names})
                (folder / "SHA256SUMS").write_bytes(manifest)
                with patch("oamd.receipt._read_entry") as read, self.assertRaises(ValueError):
                    load_verified(folder, study.digest(manifest), names)
                read.assert_not_called()

    def test_dangerous_names_and_malformed_pins(self):
        for k in ("../outside", ".git", "dir/file", "a\nb", "SHA256SUMS"):
            with self.subTest(name=k), self.assertRaises(ValueError):
                load_verified(self.folder, self.pin, self.names | {k})
        for p in (self.pin.upper(), self.pin+"\n", "", self.pin[:-1]):
            with self.subTest(pin=p), self.assertRaises(ValueError):
                load_verified(self.folder, p, self.names)
