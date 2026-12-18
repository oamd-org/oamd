"""Offline checks. A fake external tool is only used inside temporary test folders."""

import json
import os
import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from oamd import (
    discovery,
    publisher,
    reasoning,
    state,
)
from oamd import (
    formal_verification as formal,
)
from oamd import (
    orchestrator as pipe,
)
from oamd.__main__ import backup, revise
from tests.test_github import FakeGitHub

FORM = dict(
    left=[[2, 0, 0, 0, 0, 1, -1], [2, 0, 0, -1, 0, 0, 1]],
    right=[[1, 0, 0, -1, 0, 1, 0]],
    sos=[[1, 0, 0, 1, 0, 1, -2]],
)
CONFIG = dict(
    mode="research", publish=False, max_failures=2, max_repairs=1, sources=["arxiv", "crossref"]
)
LEAD = dict(title="A test problem on path bounds", url="http://arxiv.org/abs/0000.00000", score=2)
RECORDS = [
    dict(
        source=s,
        title="Path bounds for test " + s,
        url="https://arxiv.org/abs/0000.00000" if s == "arxiv" else "https://doi.org/10.0000/test",
        abstract="test",
    )
    for s in CONFIG["sources"]
]


class Pipeline(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = state.connect(self.root / "test.sqlite")
        self.addCleanup(lambda: self.db.close())

    def test_negative_sources(self):
        original = discovery.reproduction(0)
        src = formal.canonical(original)
        for change in (
            "sorry",
            "admit",
            "axiom hacked : False",
            "exact False.elim bad",
            "by native_decide",
            "run_tac skip",
            "unsafe def hack := 1",
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                formal.validate(original, src.replace("ring", change))
        for field in ("lean_statement", "statement", "derivation", "tactic"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                formal.validate(dict(original, **{field: "True"}), src)
        for axioms in ("sorryAx", "False", "propext, helperAx", "Lean.ofReduceBool"):
            with self.assertRaises(ValueError):
                formal.audit(f"'oamd_main' depends on axioms: [{axioms}]")
        for missing in ("", "success", "unrelated depends on axioms: [propext]"):
            with self.assertRaises(ValueError):
                formal.audit(missing)

    def test_each_generated_claim_is_audited(self):
        valid = "'oamd_main' depends on axioms: [propext]"
        for output in (
            valid,
            valid + "\n" + valid,
            valid + "\n'oamd_optimal' depends on axioms: [sorryAx]",
        ):
            with self.assertRaises(ValueError):
                formal.named_audits(output, True)

    def test_ambiguous_review_and_duplicate_prior_work(self):
        with self.assertRaises(ValueError):
            pipe.review.verdict('{"sound":false,"sound":true}', ("sound",))
        self.assertTrue(pipe.review.assessment("path bounds", RECORDS))
        for change in [
            dict(title=RECORDS[0]["title"]),
            dict(url=RECORDS[0]["url"]),
            dict(source="arxiv"),
            dict(title="Unrelated"),
        ]:
            self.assertIsNone(
                pipe.review.assessment("path bounds", [RECORDS[0], dict(RECORDS[1], **change)])
            )

    def test_failure_blocks(self):
        item = discovery.reproduction(3)
        for error, status in [(FileNotFoundError(), "blocked"), (ValueError(), "failed")]:
            with (
                patch.object(formal, "run", side_effect=error),
                patch.object(publisher.github, "publish_pair") as send,
            ):
                report = publisher.package(self.root, item)
                self.assertEqual(report["status"], status)
                with self.assertRaises(ValueError):
                    publisher.release_gate(
                        self.root,
                        dict(item, id="OAMD-2026-0001", kind="candidate"),
                        report,
                        {},
                        db=self.db,
                        key="invalid",
                        records=[],
                    )
                send.assert_not_called()

    def test_search_disproof_and_bad_certificates(self):
        result, rejected = discovery.path_demo()
        self.assertEqual([k for k, _ in rejected], [4, 3, 2])
        self.assertEqual(result, discovery.certificate(FORM))
        for matrix in ([], [[1] * 6], [[100] * 7], [[True] * 7], [["run"] * 7], [[1] * 7]):
            with self.assertRaises(ValueError):
                discovery.certificate(dict(FORM, sos=matrix))
        with self.assertRaises(discovery.Disproved):
            discovery.certificate(dict(FORM, right=[[4, *FORM["right"][0][1:]]]))

    def test_resume_backup_and_deduplication(self):
        state.ingest(self.db, "test", RECORDS, [LEAD, LEAD])
        key = self.db.execute("select key from jobs").fetchone()[0]
        first = state.ident(self.db, key, "2026")
        state.checkpoint(self.db, key, "INVESTIGATING", dict(lead=LEAD))
        self.db.close()
        self.db = state.connect(self.root / "test.sqlite")
        state.ingest(self.db, "test", RECORDS, [LEAD])
        self.assertEqual(state.ident(self.db, key, "2027"), first)
        self.assertEqual(state.metrics(self.db)["opportunities"], 1)
        self.assertEqual(state.metrics(self.db)["INVESTIGATING"], 1)
        copy = backup(self.db, self.root)
        db = sqlite3.connect(Path(copy["backup"]) / "oamd.sqlite")
        self.assertEqual(db.execute("select state from jobs").fetchone()[0], "INVESTIGATING")
        db.close()

    def test_switch_alone_cannot_publish(self):
        with (
            patch.object(publisher.github, "publish_pair") as send,
            self.assertRaises(RuntimeError),
        ):
            pipe.cycle(self.db, dict(CONFIG, publish=True), self.root)
        send.assert_not_called()

    def test_budget_pause_and_retry_limit(self):
        state.ingest(self.db, "test", RECORDS, [LEAD])
        with patch.object(pipe, "qualified", return_value=True):
            with patch.object(pipe.review, "screen", side_effect=reasoning.BudgetError()):
                with self.assertRaises(reasoning.BudgetError):
                    pipe.cycle(self.db, CONFIG, self.root)
            self.assertEqual(self.db.execute("SELECT failed FROM jobs").fetchone()[0], 0)
            with patch.object(pipe.review, "screen", side_effect=RuntimeError()):
                for i in range(2):
                    with self.assertRaises(RuntimeError):
                        pipe.cycle(self.db, CONFIG, self.root)
            self.assertEqual(state.metrics(self.db)["ARCHIVED"], 1)

    def test_simulated_discovery_to_release_and_retraction(self):
        state.ingest(self.db, "test", RECORDS, [LEAD])

        def fake_run(work, log):
            (work / "Main.lean").read_text()
            log.extend(["exit 0", "exit 0", "replaying Main with --fresh", "exit 0"])
            return (
                ["propext"],
                "'oamd_main' depends on axioms: [propext]\n'oamd_optimal' depends on axioms: [propext]",
            )

        responses = [
            dict(viable=True),
            dict(
                FORM,
                title="Test inequality",
                motivation="Test formal mapping",
                limitations="Three real variables",
                query="path bounds",
            ),
            dict(sound=True, useful=True, correspondence=True, rationale="Test rationale"),
            dict(
                distinct=True,
                sufficient=True,
                comparison="Example comparison",
                uncertainty="Potential overlap",
            ),
        ]
        with (
            patch.object(pipe, "qualified", return_value=True),
            patch.object(pipe.literature, "search", return_value=RECORDS),
            patch.object(formal, "run", side_effect=fake_run),
            patch.dict(
                os.environ,
                OAMD_REPO="test/test",
                OAMD_GITHUB_TOKEN="test",
                OAMD_SITE_REPO="test/site",
                OAMD_SITE_TOKEN="test-site",
            ),
            patch.object(
                publisher.github, "publish_pair", return_value="https://example.org"
            ) as send,
        ):
            for i, response in enumerate(responses):
                with self.assertRaises(reasoning.BudgetError):
                    pipe.cycle(self.db, CONFIG, self.root)
                claim = reasoning.claim(self.db, "codex", now=i * reasoning.WINDOW)
                self.assertEqual(claim["role"], ("screen", "derive", "review", "review")[i])
                reasoning.complete(self.db, claim["ticket"], "gpt-test", json.dumps(response))
                self.db.close()
                self.db = state.connect(self.root / "test.sqlite")
            self.assertEqual(pipe.cycle(self.db, CONFIG, self.root)["state"], "RELEASE_READY")
            send.assert_not_called()
            raw = self.db.execute("SELECT data FROM jobs").fetchone()[0]
            data = json.loads(raw)
            item = data["item"]
            dest = self.root / "research" / item["id"]
            key = claim["job"]
            checks = dict(db=self.db, key=key, records=data["prior_art"])
            publisher.release_gate(dest, item, data["report"], data["evidence"], **checks)
            self.assertIn("oamd_optimal", (dest / "theorem_mapping.md").read_text())
            for rel in ("lean/Audit.lean", "verification/axioms.log", "lean/lake-manifest.json"):
                original = (dest / rel).read_bytes()
                (dest / rel).write_text("changed")
                with self.assertRaises(ValueError):
                    publisher.proof_gate(dest, item, data["report"])
                (dest / rel).write_bytes(original)
            for rel in ("paper/main.pdf", "paper/main.tex", "theorem_mapping.md"):
                original = (dest / rel).read_bytes()
                (dest / rel).write_text("unreviewed draft")
                with self.assertRaisesRegex(ValueError, "manuscript package differs"):
                    publisher.release_gate(dest, item, data["report"], data["evidence"], **checks)
                (dest / rel).write_bytes(original)
            for field in [
                "title",
                "statement",
                "lean_statement",
                "optimal_lean",
                "optimal_statement",
            ]:
                with self.assertRaises(ValueError):
                    publisher.release_gate(
                        dest,
                        dict(item, **{field: "modified"}),
                        data["report"],
                        data["evidence"],
                        **checks,
                    )
            for flag in ["sound", "useful", "correspondence"]:
                ev = dict(
                    data["evidence"], review=dict(data["evidence"]["review"], **{flag: False})
                )
                with self.assertRaises(ValueError):
                    publisher.release_gate(dest, item, data["report"], ev, **checks)
            # Even recomputing the final item fingerprint cannot authorize a new claim.
            altered = dict(item, limitations="Entirely new assumptions")
            altered_ev = dict(data["evidence"], binding=state.fingerprint(altered))
            publisher.manuscript.build_package(dest, altered, data["report"])
            with self.assertRaisesRegex(ValueError, "completed reply"):
                publisher.release_gate(dest, altered, data["report"], altered_ev, **checks)
            publisher.manuscript.build_package(dest, item, data["report"])
            for changed in [
                dict(checks, key="another-job"),
                dict(
                    checks,
                    records=[
                        dict(r, abstract=r["abstract"] + " changed") for r in data["prior_art"]
                    ],
                ),
            ]:
                with self.assertRaisesRegex(ValueError, "completed reply"):
                    publisher.release_gate(dest, item, data["report"], data["evidence"], **changed)
            for label in ("math_receipt", "prior_receipt"):
                ev = dict(data["evidence"])
                del ev[label]
                with self.assertRaisesRegex(ValueError, "review changed"):
                    publisher.release_gate(dest, item, data["report"], ev, **checks)
            self.assertEqual(reasoning.pending(self.db), [])
            self.db.execute("SAVEPOINT tamper")
            self.db.execute(
                "UPDATE reasoning_mailbox SET reply=? WHERE request=?",
                (
                    json.dumps(dict(responses[2], rationale="Changed justification")),
                    data["evidence"]["math_receipt"]["request_sha256"],
                ),
            )
            with self.assertRaisesRegex(ValueError, "changed review verdict"):
                publisher.publish(self.db, key, data)
            send.assert_not_called()
            self.db.execute("ROLLBACK TO tamper")
            self.db.execute("RELEASE tamper")
            (dest / "lean/Main.lean").write_text("sorry")
            with self.assertRaises(ValueError):
                publisher.release_gate(dest, item, data["report"], data["evidence"], **checks)
            # Release rebuilds from the sealed specification in a clean directory.
            self.assertEqual(
                pipe.cycle(self.db, dict(CONFIG, publish=True), self.root)["state"], "PUBLISHED"
            )
            send.assert_called_once()
            records, pages, repo, tag, title, summary = send.call_args.args
            self.assertIn(
                "/tree/" + tag + "/research/" + item["id"],
                pages["research/" + item["id"] + "/index.html"].decode(),
            )
            self.assertNotIn("style.css", records)
            self.assertIn("style.css", pages)
            self.assertIsNone(state.pending_delivery(self.db))
            revise(self.db, item["id"], "RETRACTED", "Test retraction")
            self.assertEqual(
                pipe.cycle(self.db, dict(CONFIG, publish=True), self.root)["state"], "RETRACTED"
            )
            self.assertTrue(send.call_args.args[3].endswith("-v2"))
            second = send.call_args.args
            self.assertNotIn("Library.lean", second[0])
        # Exercise the real two-stage transport with two in-memory GitHub endpoints.
        archive, web = FakeGitHub(), FakeGitHub()
        env = {
            "OAMD_GITHUB_TOKEN": "archive-only",
            "OAMD_SITE_TOKEN": "site-only",
            "OAMD_SITE_REPO": "example/site",
        }

        def clients(target, token):
            if target == "example/project":
                self.assertEqual(token, "archive-only")
                return archive
            self.assertEqual((target, token), ("example/site", "site-only"))
            return web

        def issue(r=records, w=pages, t=tag):
            return publisher.github.publish_pair(r, w, "example/project", t, title, summary)

        with (
            patch.dict(os.environ, env, clear=True),
            patch.object(publisher.github, "_API", side_effect=clients),
        ):
            with self.assertRaises(ValueError):
                issue(w=dict(pages, **{"catalogue.json": b"[]"}))
            with self.assertRaises(ValueError):
                issue(w=dict(pages, **{"index.html": b"changed"}))
            with self.assertRaises(ValueError):
                issue(w=dict(pages, **{"notes.txt": b"extra"}))
            with (
                patch.dict(os.environ, OAMD_SITE_TOKEN="archive-only"),
                self.assertRaises(publisher.github.PublishError),
            ):
                issue()
            self.assertFalse(archive.calls)
            web.fail_branch = True
            with self.assertRaisesRegex(publisher.github.PublishError, "interrupted branch"):
                issue()
            self.assertIn(tag, archive.releases)
            self.assertNotIn("refs/heads/gh-pages", web.refs)
            with self.assertRaisesRegex(publisher.github.PublishError, "Finish the interrupted"):
                issue(second[0], second[1], second[3])
            web.fail_branch = False
            archive.calls.clear()
            issue()
            self.assertTrue(all(c[0] == "GET" for c in archive.calls))
            self.assertEqual(len(web.commits), 1)
            self.assertEqual(web.refs["refs/heads/gh-pages"], web.refs["refs/tags/" + tag])
            self.assertNotIn("refs/heads/gh-pages", archive.refs)
            self.assertFalse(web.releases)
            issue(second[0], second[1], second[3])
            self.assertEqual(len(archive.releases), 2)
            issue()
            self.assertEqual(
                archive.refs["refs/heads/records"], archive.refs["refs/tags/" + second[3]]
            )
            self.assertEqual(web.refs["refs/heads/gh-pages"], web.refs["refs/tags/" + second[3]])

    def test_interrupted_delivery_does_not_disappear_at_retry_cap(self):
        data = dict(item={"id": "OAMD-2026-0009", "revision": 1}, lead={"score": 1})
        state.checkpoint(self.db, "first", "RELEASE_READY", data)
        env = dict(
            OAMD_REPO="test/test",
            OAMD_GITHUB_TOKEN="test",
            OAMD_SITE_REPO="test/site",
            OAMD_SITE_TOKEN="test-site",
        )
        with (
            patch.dict(os.environ, env),
            patch.object(pipe, "qualified", return_value=True),
            patch.object(publisher, "publish", side_effect=OSError("down")) as send,
        ):
            cfg = dict(CONFIG, publish=True)
            for _ in range(2):
                with self.assertRaises(OSError):
                    pipe.cycle(self.db, cfg, self.root)
            self.db.close()
            self.db = state.connect(self.root / "test.sqlite")
            state.checkpoint(self.db, "another", "RELEASE_READY", dict(data, lead={"score": 5}))
            self.assertEqual(pipe.cycle(self.db, cfg, self.root), {"delivery_waiting": "first"})
            self.assertEqual(send.call_count, 2)
            with self.assertRaises(ValueError):
                state.retry_delivery(self.db, "wrong")
            state.retry_delivery(self.db, data["item"]["id"])
            send.side_effect = None
            send.return_value = "https://example.org"
            self.assertEqual(pipe.cycle(self.db, cfg, self.root)["job"], "first")
            self.assertIsNone(state.pending_delivery(self.db))
