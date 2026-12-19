import hashlib
import unittest

from oamd.delivery import compare


class Bytes(bytes):
    pass


def _manifest(payloads):
    return "".join(
        f"{hashlib.sha256(payloads[name]).hexdigest()}  {name}\n"
        for name in sorted(payloads)
    ).encode("utf-8")


def _records(payloads):
    record = dict(payloads)
    record["SHA256SUMS"] = _manifest(payloads)
    return record


def _pages(record, index=b"<html></html>", style=b"body {}"):
    pages = dict(record)
    pages["index.html"] = index
    pages["style.css"] = style
    return pages


class DeliveryTests(unittest.TestCase):
    def test_valid_ordinary_and_binary_files(self):
        rec = _records({"readme.txt": b"hello\n", "blob.bin": b"\x00\xff\x10\x80"})
        self.assertEqual(compare(rec, _pages(rec)), 3)

    def test_page_payload_and_manifest_mutations_raise(self):
        rec = _records({"a.txt": b"alpha", "b.bin": b"\x00\x01"})
        pages = _pages(rec)
        pages["a.txt"] = b"alphA"
        with self.assertRaises(ValueError):
            compare(rec, pages)

        pages = _pages(rec)
        pages["SHA256SUMS"] = _manifest({"a.txt": b"alpha", "b.bin": b"\x00\x02"})
        with self.assertRaises(ValueError):
            compare(rec, pages)

    def test_record_mutations_raise(self):
        rec = _records({"a.txt": b"alpha"})
        rec["a.txt"] = b"beta"
        with self.assertRaises(ValueError):
            compare(rec, _pages(rec))

        rec = _records({"a.txt": b"alpha"})
        rec["SHA256SUMS"] = _manifest({"a.txt": b"beta"})
        with self.assertRaises(ValueError):
            compare(rec, _pages(rec))

    def test_page_set_must_be_exact(self):
        rec = _records({"a.txt": b"alpha"})
        valid = _pages(rec)

        for name in ("index.html", "style.css"):
            pages = dict(valid)
            del pages[name]
            with self.subTest(missing=name), self.assertRaises(ValueError):
                compare(rec, pages)

        for name in ("a.txt",):
            pages = dict(valid)
            del pages[name]
            with self.subTest(missing_record=name), self.assertRaises(ValueError):
                compare(rec, pages)

        pages = dict(valid)
        pages["extra.txt"] = b"extra"
        with self.assertRaises(ValueError):
            compare(rec, pages)

    def test_empty_records_raise(self):
        with self.assertRaises(ValueError):
            compare({}, {"index.html": b"i", "style.css": b"s"})

    def test_manifest_and_payload_requirements(self):
        rec = {"a.txt": b"alpha"}
        with self.assertRaises(ValueError):
            compare(rec, _pages(rec))

        rec = _records({})
        with self.assertRaises(ValueError):
            compare(rec, _pages(rec))

    def test_manifest_format_and_order(self):
        digest = hashlib.sha256(b"alpha").hexdigest()
        bad_manifests = [
            f"{digest} a.txt\n",
            f"{digest.upper()}  a.txt\n",
            f"{digest}  a.txt",
            f"{'0' * 64}  a.txt\n",
        ]
        for manifest in bad_manifests:
            rec = {"a.txt": b"alpha", "SHA256SUMS": manifest.encode()}
            with self.subTest(manifest=manifest), self.assertRaises(ValueError):
                compare(rec, _pages(rec))

        classic = _manifest({"a.txt": b"a", "b.txt": b"b"})
        unsorted = b"".join(reversed(classic.splitlines(keepends=True)))
        rec = {
            "a.txt": b"a",
            "b.txt": b"b",
            "SHA256SUMS": unsorted,
        }
        with self.assertRaises(ValueError):
            compare(rec, _pages(rec))

    def test_invalid_names_rejected_with_recomputed_digest_lines(self):
        bad_names = [
            "",
            ".hidden",
            "_x",
            "-x",
            "../escape.txt",
            "dir/file.txt",
            "a\\b.txt",
            "bad name.txt",
            "caf\u00e9.txt",
        ]
        for name in bad_names:
            rec = _records({"ok.txt": b"ok", name: b"bad"})
            with self.subTest(name=name), self.assertRaises(ValueError):
                compare(rec, _pages(rec))

        rec = _records({"ok.txt": b"ok"})
        pages = _pages(rec)
        pages["../extra.txt"] = b"x"
        with self.assertRaises(ValueError):
            compare(rec, pages)

    def test_web_only_names_forbidden_in_records(self):
        for name in ("index.html", "style.css"):
            rec = _records({"ok.txt": b"ok", name: b"web"})
            pages = _pages(rec)
            # Identical bytes must still fail solely because of the reserved name.
            pages[name] = rec[name]
            with self.subTest(name=name), self.assertRaises(ValueError):
                compare(rec, pages)

    def test_values_must_be_exact_bytes(self):
        rec = _records({"a.txt": b"ok"})
        variants = [bytearray(b"ok"), "ok", Bytes(b"ok")]
        for value in variants:
            bad = dict(rec)
            bad["a.txt"] = value
            with self.subTest(kind=type(value).__name__, side="records"):
                with self.assertRaises(ValueError):
                    compare(bad, _pages(rec))

            pages = _pages(rec)
            pages["a.txt"] = value
            with self.subTest(kind=type(value).__name__, side="page-payload"):
                with self.assertRaises(ValueError):
                    compare(rec, pages)

            pages = _pages(rec, style=value)
            with self.subTest(kind=type(value).__name__, side="page-web"):
                with self.assertRaises(ValueError):
                    compare(rec, pages)
