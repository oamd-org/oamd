"""Synthetic decisions and simulated Lean only. No external effects."""
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from oamd import edition, reasoning, study
from oamd import edition_review as er
from oamd.__main__ import backup
from oamd.study import digest, manifest
from tests import test_edition, test_preflight


class Intake(unittest.TestCase):
    prepare = test_edition.Edition.prepare
    package = test_edition.Edition.package
    connect = test_edition.Edition.connect
    submit = test_edition.Edition.submit
    check = test_edition.Edition.check

    def setUp(self):
        test_edition.Edition.setUp(self)
        self.results = [({"bound": []},self.first_log),(self.expected,test_preflight.LOG)]
        self.support = {name: {"test.txt": name.encode()} for name in edition.REVIEWS}
        self.support["clean_replay"] = {p:self.tree[p] for p in (
            "verification/build.log", "verification/expanded.log", "verification/report.json")}
        self.roster = dict(format=er.FORMAT, sha256=self.binding, pins=self.pin,
                           authors=[digest(b"test author")], reviews={})

    def assignments(self, held=None):
        self.assertEqual(edition.REVIEWS, er.RULES.keys())
        for name, files in self.support.items():
            support = digest(manifest(files))
            job, prompt = er.assignment(self.binding, name, support, digest(b"test reviewer"))
            req = reasoning.enqueue(self.db, job, "review", prompt)
            claim = reasoning.claim(self.db,reasoning.ROUTES["review"])
            self.assertEqual(claim["request"],req)
            reply = self.evidence[name]
            if name == held:
                reply = reply.replace(b'"pass"',b'"hold"')
            reasoning.complete(self.db,claim["ticket"],"test-reviewer",reply.decode())
            self.roster["reviews"][name] = dict(
                model="test-reviewer", request=req, context=digest(b"test reviewer"),
                reply=digest(reply), evidence=support)

    def intake(self, roster=None, pin=None):
        raw = edition.encode(self.roster if roster is None else roster)
        return er.validate(*self.args, raw, pin or digest(raw), self.support)

    def test_retry_and_restore(self):
        self.assignments()
        with patch.object(study,"verify",side_effect=self.results * 3) as replay:
            for _ in range(2):
                self.assertEqual(self.intake(),self.tree)
            dest = Path(backup(self.db,self.root)["backup"])
            self.db = self.connect(dest)
            self.args = (self.db, dest, *self.args[2:])
            self.assertEqual(self.intake(),self.tree)
        self.assertEqual(replay.call_count,6)
        self.assertEqual(self.db.execute("SELECT count(*) FROM edition_receipts").fetchone(),(1,))
        self.assertEqual(self.db.execute("SELECT count(*) FROM releases").fetchone(),(0,))
        self.db.execute("UPDATE edition_receipts SET decision=x'00'")
        with patch.object(study,"verify",side_effect=self.results), self.assertRaises(ValueError):
            self.intake()

    def test_untrusted_or_inconsistent(self):
        self.assignments()
        with patch.object(study,"verify") as run:
            with self.assertRaises(ValueError):
                self.intake(pin="0"*64)
            for field, value in (("request","0"*64), ("model","other"),
                                 ("context", self.roster["authors"][0]), ("context", "0"*64),
                                 ("reply","0"*64)):
                bad = deepcopy(self.roster)
                bad["reviews"]["rights"][field] = value
                with self.subTest(field=field), self.assertRaises(ValueError):
                    self.intake(bad)
            bad = deepcopy(self.roster)
            bad["pins"]["evidence"] = "0"*64
            with self.assertRaises(ValueError):
                self.intake(bad)
            for name in edition.REVIEWS:
                bad = deepcopy(self.roster)
                del bad["reviews"][name]
                with self.assertRaises(ValueError):
                    self.intake(bad)
            self.support["attribution"]["test.txt"] += b"x"
            with self.assertRaises(ValueError):
                self.intake()
            run.assert_not_called()

    def test_incomplete_or_edited_mailbox(self):
        self.assignments()
        self.db.execute("UPDATE reasoning_mailbox SET reply=reply||' ' WHERE request=?",
                        (self.roster["reviews"]["literature"]["request"],))
        with patch.object(study,"verify") as run, self.assertRaises(ValueError):
            self.intake()
        run.assert_not_called()

    def test_hold(self):
        self.assignments(held="correspondence")
        with patch.object(study,"verify") as run, self.assertRaisesRegex(ValueError,"held"):
            self.intake()
        run.assert_not_called()

    def test_different_clean_replay(self):
        self.support["clean_replay"]["verification/expanded.log"] += b"x"
        self.assignments()
        with patch.object(study,"verify") as run, self.assertRaisesRegex(ValueError,"independent"):
            self.intake()
        run.assert_not_called()

    def test_local_replay_still_required(self):
        self.assignments()
        with patch.object(study,"verify",side_effect=ValueError("kernel failure")), \
                self.assertRaisesRegex(ValueError,"kernel failure"):
            self.intake()
        self.assertFalse(self.db.execute(
            "SELECT 1 FROM sqlite_master WHERE name='edition_receipts'").fetchone())
