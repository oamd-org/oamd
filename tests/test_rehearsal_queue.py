import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from oamd import rehearsal, state, study, study_queue
from oamd import rehearsal_queue as queue
from oamd.__main__ import backup, main
from tests import test_rehearsal


class QueuedRehearsal(unittest.TestCase):
    prepare = test_rehearsal.Rehearsal.prepare
    package = test_rehearsal.Rehearsal.package

    def setUp(self):
        test_rehearsal.Rehearsal.setUp(self)
        self.db = self.connect(self.root)
        self.inputs = self.prepare()[:-1]
        self.queued = study_queue.submit(self.db, *self.inputs[:3])
        self.parent = self.queued["sha256"]

    def connect(self, root):
        db = state.connect(root / "oamd.sqlite")
        self.addCleanup(db.close)
        study_queue.setup(db)
        queue.setup(db)
        return db

    def check(self):
        with patch.object(study, "verify", return_value=({"bound": []}, b"parent log")):
            self.checked = study_queue.run_one(self.db, self.root / "studies")
        self.assertEqual(self.checked["state"], "CHECKED")
        return self.root / "studies" / self.checked["result"]["evidence"]

    def submit(self):
        return queue.submit(self.db, self.root, self.parent, *self.inputs[3:])

    def test_parent_must_be_checked_and_seal_exact(self):
        with self.assertRaises(ValueError):
            self.submit()
        self.check()
        for arg in range(3, 7):
            params = self.inputs.copy()
            params[arg] += "0" if arg == 6 else b" "
            with self.subTest(arg=arg), self.assertRaises(ValueError):
                queue.submit(self.db, self.root, self.parent, *params[3:])
        with self.assertRaises(ValueError):
            queue.submit(self.db, self.root, self.plan["id"], *self.inputs[3:])
        self.assertEqual(queue.listing(self.db), [])

    def test_a_rehearsal_that_could_not_run_waits(self):
        self.check()
        self.submit()
        with patch.object(rehearsal, "rehearse", side_effect=OSError("no Lean")), \
                self.assertRaises(OSError):
            queue.run_one(self.db, self.root)
        row = queue.listing(self.db)[0]
        self.assertEqual((row["state"], row["attempts"], row["message"]),
                         ("QUEUED", 0, "not_checked"))
        # A stored study that has disappeared is an integrity failure, not a missing tool.
        with patch.object(queue, "_prepare", side_effect=FileNotFoundError("evidence")):
            self.assertEqual(queue.run_one(self.db, self.root)["message"], "integrity_failure")

    def test_restore_after_interruption_and_idempotent_receipt(self):
        self.check()
        first = self.submit()
        self.assertEqual(first, self.submit())
        run = rehearsal.rehearse

        def crash(*args):
            run(*args)
            raise KeyboardInterrupt

        with patch.object(study, "verify", return_value=(self.expected, b"new log")), \
                patch.object(rehearsal, "rehearse", side_effect=crash), self.assertRaises(KeyboardInterrupt):
            queue.run_one(self.db, self.root)
        self.assertEqual(queue.listing(self.db)[0]["state"], "RUNNING")
        self.db.close()
        self.db = self.connect(self.root)
        with patch.object(study, "verify", return_value=(self.expected, b"new log")) as verify:
            final = queue.run_one(self.db, self.root)
            self.assertEqual((final["state"], final["attempts"]), ("REHEARSED", 2))
            self.assertEqual(self.submit(), final)
            self.assertEqual(queue.run_one(self.db, self.root), {"state": "IDLE"})
            verify.assert_called_once_with(self.src, self.expanded, list(self.expected))
        self.assertNotIn(str(self.root), json.dumps(final))
        self.assertIs(final["result"]["published"], False)
        self.assertIs(final["result"]["release_ready"], False)
        dest = Path(backup(self.db, self.root)["backup"])
        db = self.connect(dest)
        self.assertEqual(queue.listing(db), [final])
        self.assertEqual(study_queue.listing(db), [self.checked])
        path = dest / "rehearsals" / final["result"]["evidence"]
        self.assertEqual((path / "Expanded.lean").read_bytes(), self.expanded)
        for table in ("jobs", "releases", "identifiers"):
            self.assertEqual(db.execute("SELECT count(*) FROM " + table).fetchone()[0], 0)

    def test_parent_disk_substitution_before_worker(self):
        dest = self.check()
        self.submit()
        (dest / "verification.txt").write_bytes(b"other")
        with patch.object(study, "verify") as verify:
            self.assertEqual(queue.run_one(self.db, self.root)["message"], "integrity_failure")
            verify.assert_not_called()
        self.assertFalse((self.root / "rehearsals").exists())

    def test_delivery_report_is_bound_to_the_installed_data(self):
        self.check()
        self.submit()
        run = rehearsal.rehearse

        def swap(*args):
            result = run(*args)
            result["delivery"]["records_manifest"] = "0" * 64
            return result

        with patch.object(study, "verify", return_value=(self.expected, b"log")), \
                patch.object(rehearsal, "rehearse", side_effect=swap):
            self.assertEqual(queue.run_one(self.db, self.root)["state"], "FAILED")

    def test_damaged_stored_review_cannot_look_like_a_duplicate(self):
        self.check()
        self.submit()
        self.db.execute("UPDATE rehearsal_queue SET correspondence=X'00'")
        with self.assertRaises(ValueError):
            self.submit()

    def test_wrong_revision_same_name(self):
        self.check()
        old = self.parent
        self.plan["title"] = "New title"
        row = study_queue.submit(self.db, *self.package())
        self.parent = row["sha256"]
        self.assertNotEqual(old, self.parent)
        self.check()
        with self.assertRaises(ValueError):
            self.submit()
        self.assertEqual(queue.listing(self.db), [])

    def test_parent_status_and_input_changes_block_replay(self):
        self.check()
        self.submit()
        for command in ("UPDATE study_queue SET state='FAILED'",
                        "UPDATE study_queue SET audit=X'00'",
                        "UPDATE rehearsal_queue SET expanded=X'00'",
                        "UPDATE rehearsal_queue SET binding='other'",
                        "UPDATE rehearsal_queue SET pin='other'"):
            with self.subTest(sql=command), patch.object(study, "verify") as verify:
                self.db.execute("SAVEPOINT case_test")
                self.db.execute(command)
                self.assertEqual(queue.run_one(self.db, self.root)["message"], "integrity_failure")
                verify.assert_not_called()
                self.db.execute("ROLLBACK TO case_test")
                self.db.execute("RELEASE case_test")

    def test_interrupted_twice_advances_to_failed_fresh_replay(self):
        self.check()
        self.submit()
        self.db.execute("UPDATE rehearsal_queue SET state='RUNNING',attempts=2")
        note = self.note + b" amended"
        seal = json.dumps(dict(self.seal, correspondence_sha256=study.digest(note))).encode()
        queue.submit(self.db, self.root, self.parent, self.expanded, note, seal, study.digest(seal))
        with patch.object(study, "verify", side_effect=ValueError("private diagnostic")):
            self.assertEqual(queue.run_one(self.db, self.root)["message"], "rehearsal_failed")
        rows = queue.listing(self.db)
        self.assertEqual([r["state"] for r in rows], ["FAILED", "FAILED"])
        self.assertEqual(rows[0]["message"], "interrupted_twice")
        self.assertNotIn("private diagnostic", json.dumps(rows))

    def test_read_only_cli_and_no_implicit_dispatch(self):
        blank = self.root / "missing"
        with patch.dict(os.environ, {"OAMD_DATA": str(blank)}), patch.object(
                sys, "argv", ["oamd", "rehearsal-list"]):
            self.assertEqual(main(), [])
            self.assertFalse(blank.exists())
        self.check()
        self.submit()
        with patch.dict(os.environ, {"OAMD_DATA": str(self.root)}), patch.object(
                sys, "argv", ["oamd", "rehearsal-list"]):
            self.assertEqual(main(), queue.listing(self.db))
        self.assertEqual(study_queue.run_one(self.db, self.root)["state"], "IDLE")
        self.assertEqual(queue.listing(self.db)[0]["attempts"], 0)
