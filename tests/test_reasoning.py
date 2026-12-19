import sqlite3
import tempfile
import unittest
from pathlib import Path

from oamd import reasoning as r


class MailboxTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:", isolation_level=None)
        self.addCleanup(self.db.close)

    def queue(self, prompt, role="screen"):
        with self.assertRaises(r.BudgetError):
            r.ask(self.db, "job", role, prompt)

    def test_reply_cache(self):
        self.queue("test")
        self.queue("test")
        self.assertEqual(len(r.pending(self.db)), 1)
        ticket = r.claim(self.db, "research", 0)["ticket"]
        r.complete(self.db, ticket, "local-model", "answer", 3, 2)
        r.complete(self.db, ticket, "local-model", "answer", 3, 2)
        self.assertEqual(r.ask(self.db, "job", "screen", "test"), "answer")
        self.assertEqual(r.stats(self.db)["replies"], 1)
        self.assertEqual(r.pending(self.db), [])
        self.queue("test changed")

    def test_lease_recovery_and_immediate_reassignment(self):
        for prompt in ["a", "b", "c", "d"]:
            self.queue(prompt)
        self.queue("code", "code")
        first = r.claim(self.db, "research", 0)
        with self.assertRaises(r.BudgetError):
            r.claim(self.db, "research", r.LEASE)
        with self.assertRaises(r.BudgetError):
            r.recover(self.db, first["ticket"], r.LEASE - 1)
        r.recover(self.db, first["ticket"], r.LEASE)
        second = r.claim(self.db, "research", r.LEASE)
        with self.assertRaises(r.BudgetError):
            r.complete(self.db, first["ticket"], "local-model", "stale")
        r.complete(self.db, second["ticket"], "local-model", "answer")
        for _ in range(3):
            next_task = r.claim(self.db, "research", r.LEASE)
            r.complete(self.db, next_task["ticket"], "a different model", "answer")
        code = r.claim(self.db, "research", r.LEASE)
        self.assertEqual(code["role"], "code")
        r.complete(self.db, code["ticket"], "local-coder", "answer")
        self.assertIsNone(r.stats(self.db)["input_tokens"])

    def test_custom_routes_and_model_rules(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "workers.toml"
            path.write_text(
                '[routes]\nscreen="local"\nderive="local"\nreview="referee"\ncode="local"\n'
                '[models]\nlocal=["compact-*"]\nreferee=["special"]\n'
            )
            self.addCleanup(r.configure, None)
            r.configure(path)
            self.queue("test", "review")
            task = r.claim(self.db, "referee", 0)
            with self.assertRaises(ValueError):
                r.complete(self.db, task["ticket"], "special-2", "answer")
            r.complete(self.db, task["ticket"], "special", "answer")
            self.queue("test 2", "code")
            t = r.claim(self.db, "local", 1)
            r.complete(self.db, t["ticket"], "compact-1", "answer")
            path.write_text('[routes]\nscreen="local"\n')
            with self.assertRaises(ValueError):
                r.configure(path)
            self.assertEqual(r.ROUTES["review"], "referee")

    def test_metered_pacing(self):
        for i in range(6):
            self.queue(f"metered {i}")
        for i in range(4):
            r.record_meter(self.db, "research", True, 100+i)
            ticket = r.claim(self.db, "research", 100+i)
            with self.assertRaisesRegex(r.BudgetError, "active"):
                r.claim(self.db, "research", 100+i)
            r.complete(self.db, ticket["ticket"], "local-model", "done")
            with self.assertRaisesRegex(r.BudgetError, "subscription"):
                r.claim(self.db, "research", 100+i)
        for now, checked, allowed in [(104,104,False), (165,105,True), (106,107,True)]:
            r.record_meter(self.db, "research", allowed, checked)
            with self.assertRaisesRegex(r.BudgetError, "subscription"):
                r.claim(self.db, "research", now)
        r.record_meter(self.db, "research", False, 108)
        r.record_meter(self.db, "research", True, 107)
        with self.assertRaisesRegex(r.BudgetError, "subscription"):
            r.claim(self.db, "research", 108)
        self.assertEqual(r.stats(self.db)["active"], 0)

    def test_utf8_input_limit(self):
        self.queue("é" * (r.INPUT_BYTES // 2 + 1))
        self.assertEqual(r.pending(self.db), [])
        self.queue("é" * (r.INPUT_BYTES // 2))
        self.assertEqual(len(r.pending(self.db)), 1)

    def test_abandoned_claim_is_not_completed(self):
        req = r.enqueue(self.db, "j1", "screen", "p1")
        t = r.claim(self.db, "research", now=0)["ticket"]
        r.recover(self.db, t, now=r.LEASE)
        with self.assertRaises(ValueError):
            r.completed_reply(self.db, "j1", "screen", "p1")
        t2 = r.claim(self.db, "research", now=r.LEASE)["ticket"]
        r.complete(self.db, t2, "local-model", "ok")
        self.assertEqual(
            r.completed_reply(self.db, "j1", "screen", "p1"),
            (req, "local-model", "ok"),
        )

    def test_completed_reply_rejects_changed_or_corrupt_inputs(self):
        req = r.enqueue(self.db, "j2", "code", "p2")
        t = r.claim(self.db, "research", now=0)["ticket"]
        r.complete(self.db, t, "local-coder", "answer")
        self.assertEqual(
            r.completed_reply(self.db, "j2", "code", "p2"),
            (req, "local-coder", "answer"),
        )
        for job, role, prompt in [
            ("j2", "code", "changed"),
            ("wrong", "code", "p2"),
            ("j2", "derive", "p2"),
        ]:
            with self.assertRaises(ValueError):
                r.completed_reply(self.db, job, role, prompt)
        self.db.execute(
            "UPDATE reasoning_mailbox SET prompt=? WHERE request=?",
            ("tampered", req),
        )
        with self.assertRaises(ValueError):
            r.completed_reply(self.db, "j2", "code", "p2")


    def test_existing_assignment_is_not_silently_reassigned(self):
        self.queue("prior", "code")
        self.db.execute("UPDATE reasoning_mailbox SET provider='code'")
        with self.assertRaisesRegex(r.BudgetError, "Restore"):
            r.check_pending_routes(self.db)
        self.assertEqual(r.pending(self.db)[0]["provider"], "code")
        self.assertIsNone(r.pending(self.db)[0]["ticket"])


if __name__ == "__main__":
    unittest.main()
