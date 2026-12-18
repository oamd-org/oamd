import io
import json
import stat
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from oamd import study as s


class Study(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.src = b"theorem bound : True := trivial\n"
        self.data = {
            "lean/Main.lean": self.src, "paper.pdf": b"%PDF-test",
            "review.md": b"review", "prior.md": b"prior art", "mapping.md": b"mapping",
        }
        for name in s.PINS:
            self.data["lean/" + name] = (s.formal.LEAN / name).read_bytes()
        self.audit = b"import Main\nexample : True := bound\n"
        self.plan = dict(
            id="TEST", title="Title & <tag>", summary="<script>test</script>", domain="Math",
            review="review.md", prior_work="prior.md", mapping="mapping.md",
            paper="paper.pdf", targets=["bound"], audit_sha256=s.digest(self.audit),
        )

    def package(self, extra=None, sums=None):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            for name, data in self.data.items():
                z.writestr("Study/" + name, data)
            z.writestr("Study/SHA256SUMS", sums or s.manifest(self.data))
            if extra is not None:
                z.writestr(extra, b"x")
        blob = buf.getvalue()
        self.plan.update(archive_sha256=s.digest(blob))
        return json.dumps(self.plan).encode(), blob, self.audit

    def test_archive_rejections(self):
        link = zipfile.ZipInfo("Study/link")
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        for member in ("Study/../bad", "Study/a\\b", "Study/lean/MAIN.lean",
                       "/absolute", "Other/something", link):
            with self.subTest(member=member), self.assertRaises(ValueError):
                s.validate(*self.package(member))
        with self.assertRaisesRegex(ValueError, "manifest"):
            s.validate(*self.package(sums=b"bad"))
        self.data["lean/lean-toolchain"] = b"changed"
        with self.assertRaisesRegex(ValueError, "pin"):
            s.validate(*self.package())

    def test_reviewed_bytes_required(self):
        plan, archive, audit = self.package()
        for a, b in [(archive, audit + b"x"), (archive + b"x", audit)]:
            with self.assertRaisesRegex(ValueError, "digest"):
                s.validate(plan, a, b)
        self.plan["targets"] = ["A\n#print axioms Other"]
        with self.assertRaisesRegex(ValueError, "target"):
            s.validate(*self.package())

    def test_rejections_before_compilation(self):
        for bad in [b"axiom added : False", b"example : True := by sorry", b"admit"]:
            self.data["lean/Main.lean"] = self.src + bad
            with self.assertRaisesRegex(ValueError, "unsupported Lean"):
                s.validate(*self.package())

    def test_fresh_axiom_audit(self):
        text = "'bound' depends on axioms: [propext]"
        self.assertEqual(s.audited(["bound"], text), {"bound": ["propext"]})
        for bad in (text + "\n" + text, "", text.replace("bound", "other"),
                    text.replace("propext", "sorryAx"), text + " extra",
                    text.replace("propext", "custom.fact")):
            with self.assertRaises(ValueError):
                s.audited(["bound"], bad)

    def test_failing_verification_never_builds_page(self):
        def broken(work, log):
            def run(args):
                if args[0] == "leanchecker":
                    return "missing replay"
                if "-o" in args:
                    (work / "Main.olean").write_bytes(b"fixture")
                if args[-1] == "Names.lean":
                    return "'bound' does not depend on any axioms"
                return ""
            return run

        with patch.object(s.formal, "isolated", broken):
            with self.assertRaisesRegex(ValueError, "incomplete replay"):
                self.run_study()
        self.assertFalse((self.root / "site").exists())

    def run_study(self):
        paths = [self.root / name for name in ("plan", "archive", "audit")]
        for path, data in zip(paths, self.package(), strict=True):
            path.write_bytes(data)
        return s.study(*paths, self.root / "site")

    def test_private_page_idempotence_and_corruption(self):
        with patch.object(s, "verify", return_value=({"bound": []}, b"mock log")):
            result = self.run_study()
            self.assertFalse(result["published"])
            self.assertEqual(self.run_study(), result)
            page = Path(result["preview"])
            self.assertIn("&lt;script&gt;", (page / "index.html").read_text())
            self.assertEqual(result["links"], 12)
            (page / "Main.lean").write_text("changed")
            with self.assertRaisesRegex(ValueError, "preview changed"):
                self.run_study()
