import sqlite3
import unittest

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
        ticket = r.claim(self.db, "codex", 0)["ticket"]
        r.complete(self.db, ticket, "gpt-6-luna", "answer", 3, 2)
        r.complete(self.db, ticket, "gpt-6-luna", "answer", 3, 2)
        self.assertEqual(r.ask(self.db, "job", "screen", "test"), "answer")
        self.assertEqual(r.stats(self.db)["replies"], 1)
        self.assertEqual(r.pending(self.db), [])
        self.queue("test changed")

    def test_pacing_and_recovery(self):
        for prompt in ["a", "b", "c", "d"]:
            self.queue(prompt)
        self.queue("code", "code")
        first = r.claim(self.db, "codex", 0)
        with self.assertRaises(r.BudgetError):
            r.claim(self.db, "opencode", r.INTERVAL)
        with self.assertRaises(r.BudgetError):
            r.recover(self.db, first["ticket"], r.INTERVAL - 1)
        r.recover(self.db, first["ticket"], r.INTERVAL)
        second = r.claim(self.db, "codex", r.INTERVAL)
        with self.assertRaises(r.BudgetError):
            r.complete(self.db, first["ticket"], "gpt-6-luna", "stale")
        r.complete(self.db, second["ticket"], "gpt-6-luna", "answer")
        with self.assertRaises(r.BudgetError):
            r.claim(self.db, "codex", 2 * r.INTERVAL - 1)
        third = r.claim(self.db, "codex", 2 * r.INTERVAL)
        r.complete(self.db, third["ticket"], "gpt-6-luna", "answer")
        with self.assertRaises(r.BudgetError):
            r.claim(self.db, "codex", 3 * r.INTERVAL)
        code = r.claim(self.db, "opencode", 3 * r.INTERVAL)
        self.assertEqual(code["role"], "code")
        with self.assertRaises(ValueError):
            r.complete(self.db, code["ticket"], "gpt-6-luna", "answer")
        r.complete(self.db, code["ticket"], r.OPENCODE_MODEL, "answer")
        self.assertEqual(r.claim(self.db, "codex", r.WINDOW)["role"], "screen")
        self.assertIsNone(r.stats(self.db)["input_tokens"])

    def test_metered_pacing(self):
        for i in range(6):
            self.queue(f"metered {i}")
        for i in range(4):
            r.record_meter(self.db, "codex", True, 100+i)
            ticket = r.claim(self.db, "codex", 100+i)
            with self.assertRaisesRegex(r.BudgetError, "active"):
                r.claim(self.db, "codex", 100+i)
            r.complete(self.db, ticket["ticket"], "gpt-6-luna", "done")
            with self.assertRaisesRegex(r.BudgetError, "subscription"):
                r.claim(self.db, "codex", 100+i)
        for now, checked, allowed in [(104,104,False), (165,105,True), (106,107,True)]:
            r.record_meter(self.db, "codex", allowed, checked)
            with self.assertRaisesRegex(r.BudgetError, "subscription"):
                r.claim(self.db, "codex", now)
        r.record_meter(self.db, "codex", False, 108)
        r.record_meter(self.db, "codex", True, 107)
        with self.assertRaisesRegex(r.BudgetError, "subscription"):
            r.claim(self.db, "codex", 108)
        self.assertEqual(r.stats(self.db)["active"], 0)

    def test_utf8_input_limit(self):
        self.queue("é" * (r.INPUT_BYTES // 2 + 1))
        self.assertEqual(r.pending(self.db), [])
        self.queue("é" * (r.INPUT_BYTES // 2))
        self.assertEqual(len(r.pending(self.db)), 1)

    def test_abandoned_claim_is_not_completed(self):
        req = r.enqueue(self.db, "j1", "screen", "p1")
        t = r.claim(self.db, "codex", now=0)["ticket"]
        r.recover(self.db, t, now=r.INTERVAL)
        with self.assertRaises(ValueError):
            r.completed_reply(self.db, "j1", "screen", "p1")
        t2 = r.claim(self.db, "codex", now=r.INTERVAL)["ticket"]
        r.complete(self.db, t2, "gpt-6-luna", "ok")
        self.assertEqual(
            r.completed_reply(self.db, "j1", "screen", "p1"),
            (req, "gpt-6-luna", "ok"),
        )

    def test_completed_reply_rejects_changed_or_corrupt_inputs(self):
        req = r.enqueue(self.db, "j2", "code", "p2")
        t = r.claim(self.db, "opencode", now=0)["ticket"]
        r.complete(self.db, t, r.OPENCODE_MODEL, "answer")
        self.assertEqual(
            r.completed_reply(self.db, "j2", "code", "p2"),
            (req, r.OPENCODE_MODEL, "answer"),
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


if __name__ == "__main__":
    unittest.main()
