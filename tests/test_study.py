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

    def queue(self):
        from oamd import state, study_queue

        db = state.connect(self.root / "oamd.sqlite")
        self.addCleanup(db.close)
        study_queue.setup(db)
        return db, study_queue

    def test_list_during_writer_lock_and_uncommitted_update(self):
        import fcntl
        import os
        import sys

        from oamd import state
        from oamd.__main__ import main

        folder = self.root / "queue #? space"
        with patch.dict(os.environ, {"OAMD_DATA": str(folder)}), patch.object(
            sys, "argv", ["oamd", "study-list"]
        ):
            self.assertEqual(main(), [])
            self.assertFalse(folder.exists())
            folder.mkdir()
            self.root = folder
            path = folder / "oamd.sqlite"
            state.connect(path).close()
            self.assertEqual(main(), [])
            self.assertFalse((folder / "worker.lock").exists())
            db, queue = self.queue()
            row = queue.submit(db, *self.package())
            with (folder / "worker.lock").open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                db.execute("BEGIN IMMEDIATE")
                db.execute("UPDATE study_queue SET state='RUNNING',attempts=1")
                self.assertEqual(main(), [row])
                db.commit()
                self.assertEqual(main(), [dict(row, state="RUNNING", attempts=1)])
                with patch.object(sys, "argv", ["oamd", "study-next"]):
                    with self.assertRaises(BlockingIOError):
                        main()

    def test_a_check_that_could_not_run_is_no_failure(self):
        from oamd import published

        db, queue = self.queue()
        inputs = self.package()
        first = queue.submit(db, *inputs)
        lost = ValueError("isolated check failed: lean (exit 1): Failed to connect to bus")
        for error, ready in ((s.formal.Stopped("killed"), True), (FileNotFoundError("no Lean"), True),
                             (OSError("disk full"), True), (lost, False)):
            with self.subTest(error=error), patch.object(s, "verify", side_effect=error), \
                    patch.object(published, "runner", return_value=dict(ready=ready)), \
                    self.assertRaises(type(error)):
                queue.run_one(db, self.root / "studies")
            row = queue.listing(db)[0]
            self.assertEqual((row["state"], row["attempts"], row["message"]),
                             ("QUEUED", 0, "not_checked"))
        self.assertEqual(queue.submit(db, *inputs)["id"], first["id"])
        # It waits behind a study that has not been tried.
        db.execute("""INSERT INTO study_queue(name,plan,archive,audit,sha256)
                      VALUES('other',x'00',x'00',x'00','wrong')""")
        self.assertEqual(queue.run_one(db, self.root / "studies")["name"], "other")
        with patch.object(s, "verify", return_value=({"bound": []}, b"mock log")):
            row = queue.run_one(db, self.root / "studies")
        self.assertEqual((row["id"], row["state"], row["message"]), (first["id"], "CHECKED", None))
        # The same words from a working sandbox are a real rejection.
        db.execute("UPDATE study_queue SET state='QUEUED'")
        with patch.object(s, "verify", side_effect=lost), \
                patch.object(published, "runner", return_value=dict(ready=True)):
            self.assertEqual(queue.run_one(db, self.root / "studies")["state"], "FAILED")

    def test_durable_deduplication_and_backup(self):
        from oamd import state
        from oamd.__main__ import backup

        db, queue = self.queue()
        package = self.package()
        row = queue.submit(db, *package)
        self.assertEqual(row, queue.submit(db, *package))
        db.close()
        db = state.connect(self.root / "oamd.sqlite")
        self.addCleanup(db.close)
        with patch.object(s, "verify", return_value=({"bound": []}, b"mock log")) as run:
            checked = queue.run_one(db, self.root / "studies")
            self.assertEqual(checked["state"], "CHECKED")
            self.assertEqual(queue.submit(db, *package), checked)
            self.assertEqual(queue.run_one(db, self.root)["state"], "IDLE")
            run.assert_called_once()
        self.assertNotIn(str(self.root), json.dumps(checked))
        dest = Path(backup(db, self.root)["backup"])
        copy = state.connect(dest / "oamd.sqlite")
        self.addCleanup(copy.close)
        self.assertEqual(queue.listing(copy), [checked])
        path = dest / "studies" / checked["result"]["evidence"]
        self.assertEqual((path / "study.zip").read_bytes(), package[1])
        for table in ("jobs", "releases", "identifiers"):
            self.assertEqual(copy.execute("SELECT count(*) FROM " + table).fetchone()[0], 0)

    def test_recovery_is_bounded_and_advances(self):
        db, queue = self.queue()
        queue.submit(db, *self.package())
        self.plan["title"] = "Revised"
        queue.submit(db, *self.package())
        for attempt in [1, 2]:
            with patch.object(s, "verify", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
                queue.run_one(db, self.root)
            rows = queue.listing(db)
            self.assertEqual((rows[0]["state"], rows[0]["attempts"]), ("RUNNING", attempt))
            self.assertEqual(rows[1]["attempts"], 0)
        with patch.object(s, "verify", return_value=({"bound": []}, b"log")):
            self.assertEqual(queue.run_one(db, self.root)["state"], "CHECKED")
        self.assertEqual(queue.listing(db)[0]["message"], "interrupted_twice")

    def test_tamper_and_failures_are_terminal(self):
        db, queue = self.queue()
        raw, archive, audit = self.package()
        with self.assertRaises(ValueError):
            queue.submit(db, raw, archive, audit + b"changed")
        self.assertEqual(queue.listing(db), [])
        queue.submit(db, raw, archive, audit)
        db.execute("UPDATE study_queue SET archive=?", (b"changed",))
        with patch.object(s, "verify") as run:
            self.assertEqual(queue.run_one(db, self.root)["message"], "integrity_failure")
            run.assert_not_called()
        self.plan["title"] = "Revision"
        queue.submit(db, *self.package())
        with patch.object(s, "verify", side_effect=RuntimeError("private content")):
            self.assertEqual(queue.run_one(db, self.root)["state"], "FAILED")
        self.assertNotIn("private content", json.dumps(queue.listing(db)))
        self.assertEqual(queue.run_one(db, self.root)["state"], "IDLE")

    def test_interrupted_recheck_survives_restart(self):
        from oamd import state

        db, queue = self.queue()
        queue.submit(db, *self.package())
        with patch.object(s, "verify", side_effect=SystemExit), self.assertRaises(SystemExit):
            queue.run_one(db, self.root)
        db.close()
        db = state.connect(self.root / "oamd.sqlite")
        self.addCleanup(db.close)
        with patch.object(s, "verify", return_value=({"bound": []}, b"log")):
            row = queue.run_one(db, self.root)
        self.assertEqual((row["state"], row["attempts"]), ("CHECKED", 2))

    def test_last_exhausted_job_reports_failure(self):
        db, queue = self.queue()
        queue.submit(db, *self.package())
        db.execute("UPDATE study_queue SET state='RUNNING', attempts=2")
        self.assertEqual(queue.run_one(db, self.root)["message"], "interrupted_twice")
        self.assertEqual(queue.run_one(db, self.root)["state"], "IDLE")
