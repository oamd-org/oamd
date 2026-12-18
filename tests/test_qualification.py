from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from oamd import discovery, orchestrator, state
from oamd import formal_verification as formal


class QualificationTests(TestCase):
    def test_symbolic_reproductions_and_mapping(self):
        for i in range(5):
            item = discovery.reproduction(i)
            self.assertIn(item["lean_statement"], formal.canonical(item))
        item = discovery.reproduction(0)
        with self.assertRaises(ValueError):
            formal.correspondence(dict(item, statement=item["statement"].replace("1-a", "2-a")))
        with self.assertRaises(ValueError):
            formal.correspondence(dict(item, statement=item["statement"].replace("a, x", "x")))
        with self.assertRaises(ValueError):
            formal.algebra("print(x)", ["x"])

    def test_qualification_fails_when_prover_missing(self):
        with TemporaryDirectory() as tmp:
            db = state.connect(Path(tmp) / "test.sqlite")
            self.addCleanup(db.close)
            db.execute("INSERT INTO settings VALUES('qualified',?)", (orchestrator.build_id(),))
            with (
                patch.object(orchestrator.subprocess, "run"),
                patch.object(formal, "run", side_effect=FileNotFoundError("offline")),
            ):
                with self.assertRaises(RuntimeError):
                    orchestrator.qualify(db)
            self.assertFalse(orchestrator.qualified(db))

    def test_negative_controls_cannot_pass_on_arbitrary_failures(self):
        with patch.object(formal, "run", side_effect=ValueError("process unavailable")):
            with self.assertRaises(ValueError):
                formal.negative_checks()
        with patch.object(formal, "run", return_value=([], "")):
            with self.assertRaises(ValueError):
                formal.negative_checks()

    def test_replay_target_certificate_matches_search(self):
        item = dict(discovery.path_demo()[0], kind="candidate", spec=discovery.PATH_SPEC)
        self.assertIn("positivity", formal.canonical(item))
        for wrong in (
            "∀ c : ℝ, 2 < c → ∃ x y z : ℝ, 0 < c * 1",
            "∀ c : ℝ, 1 < c → ∃ x y z : ℝ, 0 < c * 1",
        ):
            with self.assertRaises(ValueError):
                formal.correspondence(dict(item, optimal_lean=wrong))
        with self.assertRaises(ValueError):
            formal.correspondence(dict(item, statement=item["statement"].replace(">=", ">= 1 + ")))

    def test_waiting_job_does_not_starve_another(self):
        from oamd import reasoning

        with TemporaryDirectory() as tmp:
            db = state.connect(Path(tmp) / "test.sqlite")
            self.addCleanup(db.close)
            cfg = dict(mode="research", max_failures=2, max_repairs=1, publish=False)
            for key in ("busy", "free"):
                state.checkpoint(db, key, "DISCOVERED", {"lead": {"score": 1}})
            reasoning.enqueue(db, "busy", "screen", "Review the first")
            with patch.object(orchestrator, "qualified", return_value=True):
                with self.assertRaises(reasoning.BudgetError):
                    orchestrator.cycle(db, cfg, Path(tmp))
                self.assertEqual({r["job"] for r in reasoning.pending(db)}, {"busy", "free"})
                self.assertEqual(orchestrator.cycle(db, cfg, Path(tmp)), {"waiting": 2})

    def test_search_fails_closed(self):
        with TemporaryDirectory() as tmp:
            with patch.object(formal, "run", side_effect=FileNotFoundError("offline")):
                with self.assertRaises(RuntimeError):
                    orchestrator.path_investigation(Path(tmp))
            self.assertFalse((Path(tmp) / "site").exists())
            self.assertIn("blocked", (Path(tmp) / "research/PATH-01/search.json").read_text())
