import tempfile
import unittest
from pathlib import Path

from oamd import reasoning, state


class PersistentControls(unittest.TestCase):
    def test_resume_and_accounting(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "queue.sqlite"
            db = state.connect(path)
            for i in range(2):
                reasoning.enqueue(db, "INV-1", "review", f"math {i}")
            ticket = reasoning.claim(db, "research", 10)["ticket"]
            db.close()
            db = state.connect(path)
            self.addCleanup(db.close)
            with self.assertRaises(reasoning.BudgetError):
                reasoning.claim(db, "research", 11)
            with self.assertRaises(ValueError):
                reasoning.complete(db, ticket, " ", "no")
            reasoning.complete(db, ticket, "example-reader", "report")
            self.assertEqual(reasoning.claim(db, "research", 12)["prompt"], "math 1")
            self.assertIsNone(state.metrics(db)["tokens"]["input"])
            self.assertEqual(reasoning.ask(db, "INV-1", "review", "math 0"), "report")
