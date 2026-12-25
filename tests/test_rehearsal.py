import json
import unittest
from unittest.mock import patch

from oamd import rehearsal as r
from oamd import study
from tests import test_study


def dump(obj):
    return json.dumps(obj).encode()


class Rehearsal(unittest.TestCase):
    setUp = test_study.Study.setUp
    package = test_study.Study.package

    def prepare(self):
        self.plan.update(r.DOCS)
        self.data = {k: self.data.get(k, b"text") for k in r.REQUIRED}
        self.expanded = self.audit + b"-- separate spec\n"
        self.note = b"independent assessment"
        self.log = b"prior replay log"
        self.expected = {"support": ["propext"], "bound": []}
        self.meta = {k: self.plan[k] for k in ("id", "title", "summary", "audit_sha256", "domain")}
        ident = dict(lean=r.VERSION, mathlib=r.REV, source_sha256=r.digest(self.src))
        self.meta.update(**ident, tests=["tests/controls"], theorems=["bound"], version=1,
                         status="private-preview", human_reviewed=False, public_release=False,
                         peer_reviewed=False, novelty="AI-assessed candidate")
        self.data.update({
            "tests/controls": b"sample", "lean/Audit.lean": self.audit,
            "paper/main.pdf": b"%PDF-input", "paper/index.html": b"<script>untrusted</script>",
            "verification/replay.log": self.log, "metadata.json": dump(self.meta),
            "verification/axioms.json": dump(dict(**ident, replay=True, status="replayed",
                                                   axioms=self.expected)),
            "verification/report.json": dump(dict(**ident, replay=True, scope="private-replay",
                published=False, audit_sha256=r.digest(self.audit), log_sha256=r.digest(self.log),
                axioms={"bound": []})),
        })
        raw, archive, audit = self.package()
        self.seal = dict(scope="private-correspondence-v1", verdict="pass", targets=["bound"],
                         declarations=list(self.expected), plan_sha256=r.digest(raw),
                         archive_sha256=r.digest(archive), audit_sha256=r.digest(audit),
                         expanded_sha256=r.digest(self.expanded), source_sha256=r.digest(self.src),
                         manuscript_sha256=r.digest(self.data["paper/main.tex"]),
                         correspondence_sha256=r.digest(self.note))
        seal = dump(self.seal)
        self.dest = self.root / "previews"
        return [raw, archive, audit, self.expanded, self.note, seal, r.digest(seal), self.dest]

    def test_rehearsal_reproducible_with_fresh_all_declaration_query(self):
        args = self.prepare()
        with patch.object(study, "verify", return_value=(self.expected, b"new log")) as verify:
            result = r.rehearse(*args)
            pair = result["delivery"]
            self.assertEqual(pair["tag"], "private-study-" + result["evidence"])
            self.assertEqual(pair["shared_files"], 16)
            for flag in ("archive_reused", "site_reused"):
                self.assertIs(pair[flag], True)
            for flag in ("published", "release_ready"):
                self.assertIs(pair[flag], False)
            verify.assert_called_once_with(self.src, self.expanded, ["support", "bound"])
            self.assertEqual(result, r.rehearse(*args))
            dest = self.dest / result["evidence"]
            self.assertEqual((dest / "study.zip").read_bytes(), args[1])
            self.assertEqual((dest / "verification.txt").read_bytes(), b"new log")
            page = (dest / "index.html").read_text()
            self.assertNotIn("<script>", page)
            self.assertIn("Expanded.lean", page)
            report = json.loads((dest / "report.json").read_text())
            self.assertEqual(report["expanded_sha256"], r.digest(self.expanded))
            self.assertEqual(report["axioms"], self.expected)
            self.assertIs(report["release_ready"], False)
            self.assertIs(report["published"], False)
            (dest / "verification.txt").write_bytes(self.log)
            with self.assertRaises(ValueError):
                r.rehearse(*args)

    def test_delivery_interruption_blocks_preview(self):
        args = self.prepare()
        with patch.object(study, "verify", return_value=(self.expected, b"log")), \
             patch.object(r.delivery.shadow, "_install", side_effect=ValueError("interrupted")):
            with self.assertRaisesRegex(ValueError, "interrupted"):
                r.rehearse(*args)
        self.assertEqual(list(self.dest.iterdir()), [])

    def test_changed_archive_with_new_checksums(self):
        args = self.prepare()
        for name in ("lean/Main.lean", "lean/Audit.lean", "paper/main.tex", "LICENSE",
                     "novelty_assessment.md", "verification/build.log", "paper/main.pdf"):
            with self.subTest(name=name), patch.dict(self.data, {name: self.data[name] + b"x"}):
                with self.assertRaises(ValueError):
                    r.rehearse(*self.package(), *args[3:])
        self.assertFalse(self.dest.exists())

    def test_stale_or_incomplete_review(self):
        args = self.prepare()
        for i in range(6):
            changed = args.copy()
            changed[i] += b" "
            with self.subTest(i=i), self.assertRaises(ValueError):
                r.rehearse(*changed)
        for change in ({"verdict": "hold"}, {"targets": []}, {"declarations": ["bound"]},
                       {"scope": "public"}, {"extra": True}):
            seal = dump(dict(self.seal, **change))
            with self.assertRaises(ValueError):
                r.rehearse(*args[:5], seal, r.digest(seal), self.dest)
        for source in (self.audit, b"import Main\nexample : True := trivial\n",
                       b"import Main\nexample : True := by sorry -- bound\n"):
            seal = dump(dict(self.seal, expanded_sha256=r.digest(source)))
            with self.assertRaises(ValueError):
                r.rehearse(*args[:3], source, self.note, seal, r.digest(seal), self.dest)
        self.assertFalse(self.dest.exists())

    def test_invalid_layout_and_metadata(self):
        self.prepare()
        for change in ({"theorems": []}, {"version": True}, {"tests": []}, {"human_reviewed": 0},
                       {"peer_reviewed": True}, {"public_release": True}, {"status": "published"}):
            with patch.dict(self.data, {"metadata.json": dump(dict(self.meta, **change))}):
                with self.assertRaises(ValueError):
                    r.package(self.plan, self.data, self.audit)
        with patch.dict(self.data, {"extra.txt": b"extra"}), self.assertRaises(ValueError):
            r.package(self.plan, self.data, self.audit)
        del self.data["CITATION.cff"]
        with self.assertRaises(ValueError):
            r.package(self.plan, self.data, self.audit)

    def test_no_output_after_replay_failure_or_disagreement(self):
        args = self.prepare()
        with patch.object(study, "verify", side_effect=ValueError("failed")):
            with self.assertRaisesRegex(ValueError, "failed"):
                r.rehearse(*args)
        for axioms in ({"bound": []}, dict(self.expected, support=[])):
            with patch.object(study, "verify", return_value=(axioms, b"log")):
                with self.assertRaisesRegex(ValueError, "fresh proof"):
                    r.rehearse(*args)
        self.assertFalse(self.dest.exists())
