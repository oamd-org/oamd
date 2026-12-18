import json
import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from oamd import literature, orchestrator, reasoning, state


class Screening(TestCase):
    def test_reported_solutions_and_open_extensions(self):
        cases = [
            ("Inequalities", "We discuss the Wehrl conjecture. This conjecture was settled by A."),
            ("Hunter's conjecture", "We prove Hunter's conjecture."),
            (
                "Sharp estimates",
                "The best constant remains open. In this paper, we give the optimal constant.",
            ),
            ("A proof", "We prove a result conjectured by A."),
            ("Matroids", "We classify functions, resolving the degree-one conjecture."),
        ]
        for title, abstract in cases:
            with self.subTest(title=title):
                record = dict(title=title, abstract=abstract, source="s", url="x")
                self.assertEqual(literature.opportunities([record]), [])
                record["abstract"] += " Stability remains open."
                candidates = literature.opportunities([record])
                self.assertEqual([x["evidence"] for x in candidates], ["Stability remains open."])

    def test_partial_and_unrelated_claims_survive(self):
        for abstract in (
            "We prove a special case of the conjecture.",
            "The optimal constant remains open. We prove existence.",
            "We prove a bound but uniqueness remains open.",
            "We prove a lemma. This conjecture remains open.",
        ):
            self.assertTrue(literature.opportunities([dict(title="Work", abstract=abstract)]))

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        self.db = state.connect(self.root / "db")
        self.addCleanup(self.db.close)
        state.checkpoint(self.db, "job", "DISCOVERED", {"lead": {"score": 1}})
        self.reason = "The source already reports its solution."

    def test_retire_before_dispatch(self):
        reasoning.enqueue(self.db, "job", "screen", "question")
        reasoning.enqueue(self.db, "other", "screen", "another")
        self.assertEqual(state.archive_lead(self.db, "job", self.reason)["screens_closed"], 1)
        self.assertTrue(state.archive_lead(self.db, "job", self.reason)["already_archived"])
        self.assertEqual(reasoning.stats(self.db)["replies"], 0)
        self.assertEqual(reasoning.stats(self.db)["claims_24h"]["codex"], 0)
        self.assertEqual(reasoning.claim(self.db, "codex")["job"], "other")
        self.assertEqual(
            self.db.execute("SELECT count(*) FROM events WHERE state='ARCHIVED'").fetchone()[0], 1
        )

    def test_never_cancel_claimed_or_later_work(self):
        reasoning.enqueue(self.db, "job", "screen", "question")
        ticket = reasoning.claim(self.db, "codex")["ticket"]
        with self.assertRaises(ValueError):
            state.archive_lead(self.db, "job", self.reason)
        self.assertEqual(reasoning.pending(self.db)[0]["ticket"], ticket)
        state.checkpoint(self.db, "second", "SELECTED", {})
        with self.assertRaises(ValueError):
            state.archive_lead(self.db, "second", self.reason)

    def test_preserve_review_evidence_after_restart(self):
        data = {
            "proposal": {"query": "sharp graph inequality"},
            "item": {"id": "sample", "lean_statement": "x", "tactic": "t"},
        }
        config = {"sources": ["arxiv", "crossref"]}
        records = [
            dict(title="sharp graph inequality", abstract="ab", source=k, url=k)
            for k in config["sources"]
        ]
        with (
            patch.object(literature, "search", return_value=records) as fetch,
            patch.object(
                orchestrator.review,
                "novelty",
                side_effect=[reasoning.BudgetError("waiting"), {"distinct": False}],
            ) as reviewer,
        ):
            with self.assertRaises(reasoning.BudgetError):
                orchestrator.advance(self.db, "job", "VERIFIED", data, config, self.root)
            db = state.connect(self.root / "db")
            self.addCleanup(db.close)
            saved = json.loads(db.execute("SELECT data FROM jobs WHERE key='job'").fetchone()[0])
            self.assertEqual(
                orchestrator.advance(db, "job", "VERIFIED", saved, config, self.root), "ARCHIVED"
            )
            self.assertEqual(fetch.call_count, 1)
            self.assertEqual(reviewer.call_args.args[-1], records)
