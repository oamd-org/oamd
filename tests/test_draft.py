import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from oamd import __main__ as cli
from oamd import draft, published
from oamd import formal_verification as formal


class Drafts(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for name in ("Main.lean", "Audit.lean"):
            (self.root / name).write_text("theorem a : True := trivial\n")

    def lean(self, main=("", 0), audit=("", 0), axioms=("propext",)):
        """Stand in for the sandbox, with its log and its habit of raising."""
        answers = {"Main.lean": main, "Audit.lean": audit,
                   "Axioms.lean": (json.dumps(dict(axioms=axioms, theorems=["a"])), 0)}

        def isolated(work, log, warnings=False):
            def run(command):
                text, code = answers[command[-1]]
                log.extend(["$ " + " ".join(command), text, f"exit {code}"])
                if "-o" in command and not code:
                    (work / "Main.olean").write_bytes(b"compiled")
                if code or "sorry" in text:
                    raise ValueError("isolated check failed")
                return text
            return run
        return patch.object(formal, "isolated", isolated)

    def call(self, *words, ready=True, **answers):
        out, err = io.StringIO(), io.StringIO()
        words = ["oamd", "try-lean", str(self.root / "Main.lean"), *words]
        with self.lean(**answers), patch.object(sys, "argv", words), \
                patch.object(published, "runner", return_value=dict(ready=ready, reason="no")), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            return cli.start(), out.getvalue(), err.getvalue()

    def test_answers(self):
        audit = ("--audit", str(self.root / "Audit.lean"))
        long = "Main.lean:1:0: error: Type mismatch\n  has type\n    1 = 2\n  but is expected"
        for words, answers, code, expected in (
            ((), {}, 0, "Lean accepted the draft.\n"),
            (audit, {}, 0, "Lean accepted the draft.\n"),
            ((), dict(main=(long, 1)), 1, long),
            ((), dict(main=("warning: declaration uses `sorry`", 0), axioms=("sorryAx",)), 1,
             "not finished"),
            ((), dict(axioms=("trick",)), 1, "more than the standard axioms"),
            (audit, dict(audit=("Audit.lean:1:0: error: wrong", 1)), 1, "rejected the separate"),
        ):
            with self.subTest(answers=answers):
                got, out, err = self.call(*words, **answers)
                self.assertEqual((got, err), (code, ""))
                self.assertIn(expected, out)
                self.assertIn("This is a draft, not a check.", out)
                self.assertNotIn("PASS", out)

    def test_json_and_missing_tools(self):
        code, out, _ = self.call("--json")
        self.assertEqual((code, json.loads(out)["scope"]), (0, "draft-only"))
        code, out, err = self.call(ready=False)
        self.assertEqual((code, out), (2, ""))
        self.assertIn("NOT CHECKED", err)
        with patch.object(formal, "isolated", side_effect=AssertionError):
            draft_path = self.root / "missing.lean"
            with patch.object(published, "runner", return_value=dict(ready=True)), \
                    self.assertRaises(FileNotFoundError):
                draft.compile_draft(draft_path)


if __name__ == "__main__":
    unittest.main()
