"""Offline synthetic queue fixtures only. Never present these as research evidence."""

import json
import unittest
from unittest.mock import patch

from oamd import edition, study, study_queue
from oamd.study import digest, manifest
from tests import test_preflight as fixtures


class Edition(unittest.TestCase):
    prepare = fixtures.Preflight.prepare
    package = fixtures.Preflight.package
    connect = fixtures.Preflight.connect
    submit = fixtures.Preflight.submit

    def check(self):
        self.first_log = fixtures.LOG.replace(b"'support' depends on axioms: [propext]\n", b"")
        with patch.object(study, "verify", return_value=({"bound": []}, self.first_log)):
            self.checked = study_queue.run_one(self.db, self.root / "studies")
        self.assertEqual(self.checked["state"], "CHECKED")

    def setUp(self):
        fixtures.Preflight.setUp(self)
        self.start = (self.db, self.root, self.pin)
        self.key = "OAMD-2024-0001"
        self.row = dict(id=self.key, version=1, date="2024-02-29", state="issued",
                        reason="", previous=None)
        self.docs = {field: b"Fixture only" for field in edition.DOCUMENTS}
        self.docs.update({
            "CITATION.cff": b'version: "OAMD-2024-0001-v1"\n',
            "paper/main.pdf": b"%PDF-fixture\n%%EOF",
            "theorem_mapping.md": b"| Example | bound |",
            "paper/index.html": self.data["paper/index.html"],
        })
        self.args = (*self.start, [self.row], self.docs, None)
        self.tree = edition.assemble(*self.args)
        self.binding = digest(self.tree["SHA256SUMS"])
        self.evidence = {
            name: edition.encode(dict(check=name, sha256=self.binding, verdict="pass",
                                     assessment="Unit test fixture"))
            for name in edition.REVIEWS
        }

    def decision(self, evidence):
        data = edition.encode(dict(format="oamd-edition-review-v1", pins=self.pin,
                                   sha256=self.binding,
                                   checks={k: digest(v) for k, v in evidence.items()}))
        return data, digest(data), evidence

    def test_minimal_surface(self):
        import os
        import sys

        from oamd.__main__ import main

        self.assertNotIn("study.zip", self.tree)
        self.assertNotIn("verification/seal.json", self.tree)
        self.assertNotIn(b"script", self.tree["paper/index.html"])
        self.assertIn(b"&lt;tag&gt;", self.tree["paper/index.html"])
        self.assertEqual(self.tree["verification/expanded.log"], fixtures.LOG)
        self.assertEqual(self.tree["verification/build.log"], self.first_log)
        self.assertEqual(self.tree["lean/Expanded.lean"], self.expanded)
        self.assertIn("tests/control.py", self.tree)
        out = edition.inventory(self.db, self.root, [self.pin])
        plan = self.root / "pins.json"
        plan.write_bytes(edition.encode([self.pin]))
        with patch.dict(os.environ, {"OAMD_DATA": str(self.root)}, clear=True), \
                patch.object(sys, "argv", ["oamd", "rehearsal-inventory", "--plan", str(plan)]):
            self.assertEqual(main(), out)
        self.assertFalse(out["published"] or out["release_ready"])
        self.assertEqual(out["studies"][0]["declarations"], 2)
        with self.assertRaises(ValueError):
            edition.inventory(self.db, self.root, [self.pin] * 2)
        with self.assertRaises(ValueError):
            edition.proof(self.db, self.root, {**self.pin, "evidence": "0" * 64})
        for name in ("identifiers", "releases"):
            self.assertEqual(self.db.execute("SELECT count(*) FROM " + name).fetchone()[0], 0)

    def test_topics_travel_from_rehearsal_to_catalogue(self):
        from oamd.preflight import topic_tags

        self.assertEqual(json.loads(self.tree["metadata.json"])["tags"], ["math"])
        archive, _, _ = self.stage([], {self.key: self.tree}, self.key)
        self.assertEqual(json.loads(archive["catalogue.json"])[0]["tags"], ["math"])
        for bad in (None, [], [True], ["ok", "ok"], ["other/field"], ["a\n"], ["a"*65],
                    ["bad name"], [str(i) for i in range(33)]):
            with self.subTest(tags=bad), self.assertRaises(ValueError):
                topic_tags({"tags": bad})
            meta = json.loads(self.tree["metadata.json"])
            altered = {**self.tree, "metadata.json": edition.encode(dict(meta, tags=bad))}
            altered["SHA256SUMS"] = manifest({k:v for k,v in altered.items() if k!="SHA256SUMS"})
            with self.assertRaises(ValueError):
                self.stage([], {self.key: altered}, self.key)

    def test_recheck_folder(self):
        import os
        import sys

        from oamd.__main__ import main

        root = self.root / "record"
        for name, data in self.tree.items():
            dest = root / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
        args = ["oamd", "recheck-edition", "--record", str(root),
                "--manifest-sha256", self.binding]
        results = [({"bound": []}, self.first_log), (self.expected, fixtures.LOG)]
        with patch.dict(os.environ, {"OAMD_DATA":str(self.root / "unused")}, clear=True), \
                patch.object(sys,"argv",args), patch.object(study,"verify",side_effect=results) as run:
            result = main()
            self.assertEqual(run.call_count,2)
            self.assertEqual(result["sha256"],self.binding)
            self.assertEqual(result["declarations"],2)
            self.assertEqual(result["targets"],["bound"])
            self.assertFalse((self.root / "unused").exists())
        with patch.dict(os.environ, {"OAMD_DATA":str(self.root / "unused")}, clear=True), \
                patch.object(sys,"argv",args), patch.object(study,"verify") as run:
            source = root / "lean/Main.lean"
            saved = source.read_bytes()
            source.write_bytes(saved + b" ")
            with self.assertRaisesRegex(RuntimeError, "lean/Main.lean"):
                main()
            source.write_bytes(saved)
            run.assert_not_called()
        with patch.object(study,"verify") as run:
            with self.assertRaises(ValueError):
                edition.recheck_directory(root, "0"*64)
            extra = root / "extra"
            extra.write_text("unexpected")
            with self.assertRaises(ValueError):
                edition.recheck_directory(root, self.binding)
            extra.unlink()
            (root/"lean").rename(self.root/"elsewhere")
            (root/"lean").symlink_to(self.root/"elsewhere")
            with self.assertRaises(ValueError):
                edition.recheck_directory(root, self.binding)
            run.assert_not_called()

    def test_both_replays_required(self):
        results = [({"bound": []}, self.first_log), (self.expected, fixtures.LOG)]
        with patch.object(study, "verify", side_effect=results) as run:
            out = edition.validate(*self.args, *self.decision(self.evidence))
            self.assertEqual(out, self.tree)
            self.assertEqual([c.args[1] for c in run.call_args_list], [self.audit, self.expanded])
        for wrong in [({}, fixtures.LOG), (self.expected, b"broken")]:
            with patch.object(study, "verify", side_effect=[results[0], wrong]), \
                    self.assertRaises(ValueError):
                edition.validate(*self.args, *self.decision(self.evidence))
        with patch.object(study, "verify", side_effect=ValueError("failed kernel")), \
                self.assertRaisesRegex(ValueError, "failed kernel"):
            edition.validate(*self.args, *self.decision(self.evidence))

    def test_untrusted_files_and_review(self):
        bad = {"paper/index.html": b"<article><h1>Hi</h1><script>x</script></article>",
               "paper/main.tex": b"INV-000003", "LICENSE": b" ", "paper/main.pdf": b"invalid",
               "AI_DISCLOSURE.md": b"private draft", "theorem_mapping.md": b"unbound",
               "CITATION.cff": b"version: OAMD-2024-0001-v10", "other.md": b"extra"}
        for name, value in bad.items():
            with self.subTest(name=name), self.assertRaises(ValueError):
                edition.assemble(*self.start, [self.row], {**self.docs, name: value})
        raw, pin, evidence = self.decision(self.evidence)
        with patch.object(study, "verify") as run:
            for field in self.docs:
                changed = {**self.docs, field: self.docs[field].replace(b"Proof", b"Changed") + b"x"}
                with self.subTest(field=field), self.assertRaises(ValueError):
                    edition.validate(*self.start, [self.row], changed, None, raw, pin, evidence)
            for key in evidence:
                missing = evidence.copy()
                del missing[key]
                stale = edition.encode({**json.loads(evidence[key]), "sha256": "0" * 64})
                failed = edition.encode({**json.loads(evidence[key]), "verdict": "hold"})
                for altered in [missing, {**missing, key: stale}, {**missing, key: failed}]:
                    with self.assertRaises(ValueError):
                        edition.validate(*self.args, *self.decision(altered))
            with self.assertRaises(ValueError):
                edition.validate(*self.args, raw + b" ", pin, evidence)
            run.assert_not_called()

    def test_tampering(self):
        for name in ("lean/Main.lean", "lean/Expanded.lean", "lean/lean-toolchain",
                     "verification/build.log", "tests/control.py"):
            changed = {**self.tree, name: self.tree[name] + b"x"}
            del changed["SHA256SUMS"]
            changed["SHA256SUMS"] = manifest(changed)
            with self.subTest(name=name), self.assertRaises(ValueError):
                edition.recheck(changed)
        path = self.root / "studies" / self.checked["result"]["evidence"] / "verification.txt"
        path.write_bytes(b"not a log")
        with self.assertRaises(ValueError):
            edition.proof(*self.start)

    def test_revision_sequence(self):
        correction = dict(self.row, version=2, state="corrected", reason="Fix", previous=self.binding)
        history = [self.row, correction]
        docs = {**self.docs, "CITATION.cff": b"version: OAMD-2024-0001-v2"}
        updated = edition.assemble(*self.start, history, docs, self.tree)
        self.assertEqual(json.loads(updated["metadata.json"])["history"], history)
        for bad in [dict(version=True), dict(date="2024-02-30"), dict(previous=None),
                    dict(extra=True), dict(reason="  "), dict(state="issued"), dict(version=3),
                    dict(date="2024-02-28"), dict(id="OAMD-2024-0002"), dict(previous="A"*64)]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                edition.check_history([self.row, dict(correction, **bad)], self.key)
        with self.assertRaises(ValueError):
            edition.check_history([self.row], self.key + "\n")
        with self.assertRaises(ValueError):
            edition.check_history([self.row, dict(correction, state="retracted"),
                                   dict(correction, version=3)], self.key)
        with self.assertRaises(ValueError):
            edition.assemble(*self.start, [self.row, dict(correction, previous="f"*64)],
                             docs, self.tree)
        with self.assertRaises(ValueError):
            edition.assemble(*self.start, history, docs, {**self.tree, "README.md": b"changed"})

    def stage(self, previous, editions, key, change=None):
        from oamd import snapshots

        approved = {k: digest(v["SHA256SUMS"]) for k, v in editions.items()}
        web = {k: b"test" for k in snapshots.PAGES | {"guide.html"}}
        web.update({f"research/{k}/index.html": b"entry" for k in editions})
        web[".nojekyll"] = b""
        pin = digest(manifest(web))
        if change:
            change(web)
        return edition.pair(previous, key, approved, editions, web, pin)

    def test_correction_then_retraction(self):
        from oamd import snapshots

        current, row, tree = [], self.row, self.tree
        for version, status in enumerate(("issued", "corrected", "retracted"), 1):
            if version > 1:
                row = dict(row, version=version, state=status, reason="Check <this> example",
                           previous=digest(tree["SHA256SUMS"]))
                history = [*current[0]["history"], row]
                docs = {**self.docs, "CITATION.cff": f"version: {self.key}-v{version}".encode()}
                tree = edition.assemble(*self.start, history, docs, tree)
                self.assertIn(b"Check &lt;this&gt;", tree["paper/index.html"])
                with self.assertRaises(ValueError):
                    self.stage([], {self.key: tree}, self.key)
            records, pages, tag = self.stage(current, {self.key: tree}, self.key)
            self.assertEqual(tag, f"{self.key}-v{version}")
            snapshots.compare(records, pages, tag, shadow=False)
            current = json.loads(pages["catalogue.json"])
            self.assertEqual(current[0]["history"][-1]["state"], status)
            pages["research/" + self.key + "/lean/Main.lean"] += b"x"
            with self.assertRaises(ValueError):
                snapshots.compare(records, pages, tag, shadow=False)
            with self.assertRaises(ValueError):
                self.stage(current, {self.key: tree}, self.key)

    def test_unrelated_edition_and_web(self):
        first = {self.key: self.tree}
        for edit in (lambda site: site.pop("guide.html"), lambda site: site.update(other=b"x"),
                     lambda site: site.update({"rss.xml": b"changed"})):
            with self.assertRaises(ValueError):
                self.stage([], first, self.key, edit)
        records, _, _ = self.stage([], first, self.key)
        rows = json.loads(records["catalogue.json"])
        other = "OAMD-2024-0002"
        docs = {**self.docs, "CITATION.cff": f"version: {other}-v1".encode()}
        second = edition.assemble(*self.start, [dict(self.row, id=other)], docs)
        records, _, _ = self.stage(rows, {**first, other: second}, other)
        self.assertEqual(len(json.loads(records["catalogue.json"])), 2)
        with self.assertRaises(ValueError):
            self.stage(rows, {other: second}, other)
        different = edition.assemble(*self.start, [self.row], {**self.docs, "README.md": b"other"})
        with self.assertRaisesRegex(ValueError, "unrelated study"):
            self.stage(rows, {self.key: different, other: second}, other)

    def test_pair_retry_with_simulated_transport(self):
        import os

        from oamd import github
        from tests.test_github import FakeGitHub

        archive, site = FakeGitHub(), FakeGitHub()
        apis = {"example/project": archive, "example/pages": site}
        records, pages, tag = self.stage([], {self.key: self.tree}, self.key)
        args = (records, pages, "example/project", tag, "Test title", "Test summary")
        env = dict(OAMD_SITE_REPO="example/pages", OAMD_GITHUB_TOKEN="fixture-archive",
                   OAMD_SITE_TOKEN="fixture-site")
        with patch.dict(os.environ, env, clear=True), \
                patch.object(github, "_API", side_effect=lambda repo, _: apis[repo]):
            site.fail_branch = True
            with self.assertRaisesRegex(github.PublishError, "interrupted branch"):
                github.publish_pair(*args)
            self.assertIn(tag, archive.releases)
            self.assertNotIn("refs/heads/gh-pages", site.refs)
            site.fail_branch = False
            github.publish_pair(*args)
            archive.calls.clear()
            site.calls.clear()
            github.publish_pair(*args)
            self.assertTrue(all(method == "GET" for method, *_ in archive.calls + site.calls))
            self.assertEqual(site.refs["refs/heads/gh-pages"], site.refs["refs/tags/" + tag])
