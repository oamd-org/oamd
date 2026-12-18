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
        title="Path bounds for test",
        url="https://arxiv.org/abs/0000.00000",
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

    def test_failure_blocks(self):
        item = discovery.reproduction(3)
        for error, status in [(FileNotFoundError(), "blocked"), (ValueError(), "failed")]:
            with (
                patch.object(formal, "run", side_effect=error),
                patch.object(publisher.github, "publish") as send,
            ):
                report = publisher.package(self.root, item)
                self.assertEqual(report["status"], status)
                with self.assertRaises(ValueError):
                    publisher.release_gate(
                        self.root, dict(item, id="OAMD-2026-0001", kind="candidate"), report, {}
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
        with patch.object(publisher.github, "publish") as send, self.assertRaises(RuntimeError):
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
            return ["propext"], "'oamd_main' depends on axioms: [propext]"

        def fake_verify(dest, item):
            verify = original(dest, item)
            (dest / "lean/lake-manifest.json").write_text('{"test":true}')
            return verify

        original = formal.verify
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
            patch.object(reasoning, "ask", side_effect=list(map(json.dumps, responses))),
            patch.object(formal, "run", side_effect=fake_run),
            patch.object(formal, "verify", side_effect=fake_verify),
            patch.dict(os.environ, OAMD_REPO="test/test", OAMD_GITHUB_TOKEN="test"),
            patch.object(publisher.github, "publish", return_value="https://example.org") as send,
        ):
            self.assertEqual(pipe.cycle(self.db, CONFIG, self.root)["state"], "RELEASE_READY")
            send.assert_not_called()
            raw = self.db.execute("SELECT data FROM jobs").fetchone()[0]
            data = json.loads(raw)
            item = data["item"]
            dest = self.root / "research" / item["id"]
            for field in ["title", "statement", "lean_statement"]:
                with self.assertRaises(ValueError):
                    publisher.release_gate(
                        dest, dict(item, **{field: "modified"}), data["report"], data["evidence"]
                    )
            for flag in ["sound", "useful", "correspondence"]:
                ev = dict(
                    data["evidence"], review=dict(data["evidence"]["review"], **{flag: False})
                )
                with self.assertRaises(ValueError):
                    publisher.release_gate(dest, item, data["report"], ev)
            (dest / "lean/Main.lean").write_text("sorry")
            with self.assertRaises(ValueError):
                publisher.release_gate(dest, item, data["report"], data["evidence"])
            # Release rebuilds from the sealed specification in a clean directory.
            self.assertEqual(
                pipe.cycle(self.db, dict(CONFIG, publish=True), self.root)["state"], "PUBLISHED"
            )
            send.assert_called_once()
            revise(self.db, item["id"], "RETRACTED", "Test retraction")
            self.assertEqual(
                pipe.cycle(self.db, dict(CONFIG, publish=True), self.root)["state"], "RETRACTED"
            )
            self.assertTrue(send.call_args.args[2].endswith("-v2"))
