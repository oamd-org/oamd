import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from oamd import preflight, study, study_queue
from oamd import rehearsal_queue as queue
from oamd.__main__ import backup, main
from oamd.article import article
from tests import test_rehearsal_queue as qr

LOG = b"""$ lean -o Main.olean Main.lean

exit 0
$ lean Audit.lean

exit 0
$ lean Names.lean
'support' depends on axioms: [propext]
'bound' does not depend on any axioms

exit 0
$ leanchecker --fresh -v Main
replaying Main with --fresh

exit 0"""


class Preflight(unittest.TestCase):
    prepare = qr.QueuedRehearsal.prepare
    connect = qr.QueuedRehearsal.connect
    check = qr.QueuedRehearsal.check
    submit = qr.QueuedRehearsal.submit

    def package(self):
        self.meta.update(tags=["math"], tests=["tests/control.py"])
        self.data["tests/control.py"] = self.data.pop("tests/controls")
        self.data["metadata.json"] = json.dumps(self.meta).encode()
        self.data["paper/index.html"] = (
            b'<script>evil()</script><article><h1>Proof</h1><p>&lt;safe&gt;</p>'
            b'<math display="block"><mi>x</mi><mspace width="1em" /></math></article>')
        return qr.QueuedRehearsal.package(self)

    def setUp(self):
        qr.QueuedRehearsal.setUp(self)
        self.check()
        self.submit()
        with patch.object(study, "verify", return_value=(self.expected, LOG)):
            out = queue.run_one(self.db, self.root)
        self.assertEqual(out["state"], "REHEARSED")
        self.pin = dict(study_sha256=self.parent, seal_sha256=self.inputs[-1],
                        evidence=out["result"]["evidence"])
        self.build = self.root / "build"

    def test_restore_and_immutable_pair(self):
        dest = Path(backup(self.db, self.root)["backup"])
        self.db.close()
        self.db = self.connect(dest)
        out = preflight.install(self.db, dest, [self.pin], self.build)
        self.assertEqual(out, preflight.install(self.db, dest, [self.pin], self.build))
        root = Path(out["preview"])
        base = root / "research/TEST"
        self.assertFalse(out["published"] or out["release_ready"])
        self.assertGreater(out["links"], 15)
        self.assertEqual((base / "lean/Main.lean").read_bytes(), self.src)
        self.assertEqual((base / "verification/expanded.log").read_bytes(), LOG)
        self.assertEqual((base / "study.zip").read_bytes(), self.inputs[1])
        html = (base / "paper/index.html").read_text()
        self.assertIn('<math display="block">', html)
        self.assertNotIn("evil()", html)
        self.assertIn("&lt;safe&gt;", html)
        self.assertIn("&lt;script&gt;", (base / "index.html").read_text())
        self.assertEqual(json.loads((root / "catalogue.json").read_text())[0]["pins"], self.pin)
        (base / "lean/Main.lean").write_bytes(b"swapped")
        with self.assertRaises(ValueError):
            preflight.install(self.db, dest, [self.pin], self.build)
        for table in ("identifiers", "jobs", "releases"):
            self.assertEqual(self.db.execute("SELECT count(*) FROM " + table).fetchone()[0], 0)

    def test_controller(self):
        path = self.root / "pins.json"
        path.write_text(json.dumps([self.pin]))
        with patch.dict(os.environ, OAMD_DATA=str(self.root)), \
                patch.object(sys, "argv", ["oamd", "rehearsal-catalogue", "--plan", str(path)]), \
                patch("oamd.__main__.ROOT", self.root):
            (self.root / "configuration").mkdir()
            (self.root / "configuration/operation.toml").write_bytes(b"")
            self.assertIs(main()["release_ready"], False)

    def test_changed_input_and_conflicting_revision(self):
        for pins in ([], [self.pin, self.pin], [{}], [dict(self.pin, extra="invalid")],
                     *([dict(self.pin, **{k: "0"*64})] for k in self.pin)):
            with self.subTest(pins=pins), self.assertRaises(ValueError):
                preflight.install(self.db, self.root, pins, self.build)
        self.assertFalse(self.build.exists())
        self.db.execute("UPDATE rehearsal_queue SET binding='changed'")
        with self.assertRaises(ValueError):
            preflight.assemble(self.db, self.root, [self.pin])

    def test_each_changed_disk_file_is_rejected(self):
        for folder, key in (("rehearsals", self.pin["evidence"]),
                            ("studies", study_queue.listing(self.db)[0]["result"]["evidence"])):
            for path in (self.root / folder / key).iterdir():
                original = path.read_bytes()
                path.write_bytes(original + b"x")
                with self.subTest(file=path.name), self.assertRaises(ValueError):
                    preflight.assemble(self.db, self.root, [self.pin])
                path.write_bytes(original)

    def test_untrusted_database_receipt(self):
        for key, value in (("targets", True), ("release_ready", True), ("declarations", 0),
                           ("delivery.published", True), ("delivery.shared_files", 9),
                           ("delivery.unexpected", True), ("log_sha256", "0"*64)):
            with self.subTest(key=key):
                self.db.execute("SAVEPOINT bad")
                self.db.execute("UPDATE rehearsal_queue SET result=json_set(result,?,json(?))",
                                ("$." + key, json.dumps(value)))
                with self.assertRaises(ValueError):
                    preflight.assemble(self.db, self.root, [self.pin])
                self.db.execute("ROLLBACK TO bad")
                self.db.execute("RELEASE bad")
        self.db.execute("UPDATE rehearsal_queue SET state='FAILED'")
        with self.assertRaises(ValueError):
            preflight.assemble(self.db, self.root, [self.pin])

    def test_bad_logs(self):
        report = json.dumps({"axioms": self.expected}).encode()
        for bad in (LOG[:-1], LOG.replace(b"propext", b"sorryAx"), LOG.replace(b"bound", b"other"),
                    LOG.replace(b"exit 0", b"exit 1"), LOG.replace(b"--fresh", b"")):
            with self.assertRaises(ValueError):
                preflight.check_log({"report.json": report, "verification.txt": bad})


class Rendering(unittest.TestCase):
    def test_supplemental_audit_matches_replay(self):
        names = {"support": ["propext"], "bound": []}
        files = {"tests/Names.lean": b"import Main\n#print axioms support\n#print axioms bound\n",
                 "tests/axioms.log": LOG.split(b"Names.lean\n")[1].split(b"\nexit")[0]}
        preflight.check_controls(list(files), files, names)
        for path in files:
            for data in ({path: files[path]}, {**files, path: files[path] + b"extra"},
                         {**files, "tests/other." + path.split(".")[-1]: b"other"}):
                with self.subTest(paths=list(data)), self.assertRaises(ValueError):
                    preflight.check_controls(list(data), data, names)

    def test_offline_citation_and_math(self):
        body = b'<article><h1>A</h1><a href="https://example.org/p#page=2">Source</a>'
        math = b'<math><mstyle displaystyle="false"><mi>x</mi></mstyle></math></article>'
        self.assertEqual(article(body + math), b"<article><h1>A</h1>Source" + math)

    def test_hostile_markup(self):
        for body in ('<script>bad</script>', '<p onclick="x">t</p>', '<style>bad</style>',
                     '<p class="x" class="y">hi</p>', '<mspace width="url(x)" />',
                     '<math xmlns="evil"></math>', '<article></article>', '<p>',
                     '<!-- bad -->', '<a href="file:///etc">bad</a>', '<mi/>',
                     '<a href="javascript:alert(1)">text</a>', '<mstyle>x</mstyle>',
                     '<math><mstyle onclick="run">x</mstyle></math>',
                     '<a href="https://example.org/p" onclick="run">text</a>'):
            with self.subTest(body=body), self.assertRaises(ValueError):
                article(f"<article><h1>Title</h1>{body}</article>".encode())
        for bad in (b"", b"<article><h1> </h1></article>", b"<article></article>", b"<article><h1>x</h1></article>"*2):
            with self.assertRaises(ValueError):
                article(bad)
