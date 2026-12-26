import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from oamd import __main__ as cli
from oamd import commands, published, show
from oamd.discovery import ROOT


class Terminal(io.StringIO):
    def isatty(self):
        return True


class CommandLine(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def launch(self, *words, cwd=ROOT):
        """Run the real launcher."""
        env = dict(os.environ, OAMD_DATA=str(self.root / "data"))
        env.pop("OAMD_WORKERS", None)
        return subprocess.run(
            [str(ROOT / "bin/oamd"), *words],
            capture_output=True,
            text=True,
            env=env,
            cwd=cwd,
            timeout=60,
        )

    def start(self, *words, stdin=""):
        """Run in this process, which is faster. Return exit code and output."""
        out, err = io.StringIO(), io.StringIO()
        with (
            patch.object(sys, "argv", ["oamd", *words]),
            patch.object(sys, "stdin", io.StringIO(stdin)),
            patch.dict(os.environ, {"OAMD_DATA": str(self.root / "data")}),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
        ):
            os.environ.pop("OAMD_WORKERS", None)
            try:
                code = cli.start()
            except SystemExit as stop:
                code = stop.code
        return code, out.getvalue(), err.getvalue()

    def test_overview_and_help(self):
        run = self.launch()
        self.assertEqual((run.returncode, run.stderr), (0, ""))
        self.assertIn("bin/oamd recheck FOLDER", run.stdout)
        self.assertFalse((self.root / "data").exists())
        _, overview, _ = self.start("--help")
        for name in commands.COMMANDS:
            self.assertIn(f"  {name} ", overview)
            text = io.StringIO()
            with contextlib.redirect_stdout(text), self.assertRaises(SystemExit) as stop:
                commands.parse([name, "--help"])
            self.assertEqual(stop.exception.code, 0)
            self.assertIn("Example:\n  bin/oamd " + name, text.getvalue())

    def test_usage_mistakes_exit_with_two(self):
        for words, expected in (
            (["dcotor"], "Did you mean 'doctor'?"),
            (["recheck"], "name one study folder"),
            (["recheck", "a", "--record", "b"], "name one study folder"),
            (["enqueue", "--job", "A"], "--role"),
            (["claim", "--provider", "other"], "research"),
            (["study-next", "--dry-run"], "--dry-run"),
            (["correct"], "--id, --reason"),
        ):
            with self.subTest(words=words):
                code, out, err = self.start(*words)
                self.assertEqual((code, out), (2, ""))
                self.assertIn(expected, err)
                self.assertIn("--help", err)

    def test_paths_start_where_the_user_is(self):
        study = self.root / "study"
        study.mkdir()
        (study / "SHA256SUMS").write_text("0" * 64 + "  lost.txt\n")
        for words in (["recheck", "study"], ["recheck-edition", "--record", "study"]):
            run = self.launch(*words, cwd=self.root)
            self.assertEqual(run.returncode, 1)
            self.assertIn("FAIL: missing file: lost.txt", run.stderr)
        _, _, err = self.start("recheck", str(self.root))
        self.assertIn("This is a collection", err)
        self.assertIn(str(study), err)

    def test_verdicts(self):
        study = str(self.root)
        passed = dict(
            id="X",
            version=1,
            title="A \033[2Jtitle",
            status="published",
            files=1,
            theorems=1,
            written=1,
            targets=1,
            axioms=[],
            replay=True,
            sha256="0",
        )
        with patch("oamd.edition.recheck_directory", return_value=passed):
            code, out, _ = self.start("recheck", study)
            self.assertEqual(code, 0)
            self.assertTrue(out.startswith("PASS X version 1"))
            self.assertNotIn("\033", out)
            code, out, _ = self.start("recheck", study, "--json")
            self.assertEqual((code, json.loads(out)["verdict"]), (0, "PASS"))
        for error, code, verdict in (
            (ValueError("wrong axiom"), 1, "FAIL"),
            (OSError("no disk"), 2, "NOT CHECKED"),
        ):
            with patch("oamd.edition.recheck_directory", side_effect=error):
                self.assertEqual(self.start("recheck", study)[:2], (code, ""))
                got, out, err = self.start("--json", "recheck", study)
                self.assertEqual(
                    (got, json.loads(out)), (code, dict(verdict=verdict, reason=str(error)))
                )
                self.assertTrue(err.startswith(f"{verdict}: {error}"))

    def test_errors_say_what_to_do(self):
        code, _, err = self.start("claim")
        self.assertEqual(code, 1)
        self.assertIn("bin/oamd pending", err)
        self.assertNotIn("BudgetError", err)
        for error in (
            KeyboardInterrupt(),
            subprocess.CalledProcessError(3, ["lean"]),
            BlockingIOError(11, "busy"),
            KeyError("name"),
        ):
            with self.subTest(error=error), patch.object(cli, "run", side_effect=error):
                code, out, err = self.start("status")
                self.assertEqual(
                    (code, out), (130 if isinstance(error, KeyboardInterrupt) else 1, "")
                )
                self.assertGreater(len(err), 20)

    def test_mailbox_in_plain_text(self):
        def ask(*words, stdin=""):
            code, out, err = self.start(*words, stdin=stdin)
            self.assertEqual(code, 0, err)
            return out

        ask("enqueue", "--job", "MY-1", "--role", "review", stdin="Is \033]0;x\a1 = 1?")
        self.assertIn("waiting", ask("pending"))
        text = ask("claim")
        self.assertIn("1 = 1?", text)
        self.assertNotIn("\033", text)
        ticket = text.split()[1]
        self.assertIn(ticket, ask("pending"))
        self.assertIn("closed", ask("complete", "--ticket", ticket, "--model", "local", stdin="Yes."))
        self.assertIn("1 answered", ask("status"))


class Output(unittest.TestCase):
    def test_doctor(self):
        tools = dict.fromkeys(("uv", "git", "bwrap", "prlimit", "systemd-run"), "/usr/bin/x")
        result = dict(
            oamd="1",
            tools=tools,
            python="3.12",
            free_gib=50,
            proof_runner=dict(ready=True, lean="Lean (version 4.37.0, x86_64)"),
        )
        self.assertIn("Ready. Proofs can be checked", show.render("doctor", result))
        for reason, expected in (
            ("Failed to connect to user scope bus via local transport", "systemd user session"),
            ("prlimit: failed to execute /usr/bin/bwrap: No such file", "apt install bubblewrap"),
            ("bwrap: Creating new namespace failed", "system policy"),
            ("pinned Mathlib cache unavailable. Run bin/bootstrap.", "Run bin/bootstrap"),
        ):
            result.update(
                tools=dict(tools, bwrap=None), proof_runner=dict(ready=False, reason=reason)
            )
            text = show.render("doctor", result)
            self.assertIn("Not ready.", text)
            self.assertIn("missing  Bubblewrap", text)
            self.assertIn(reason, text)
            self.assertIn(expected, text)
            self.assertEqual("scripts/replay.py" in text, "user scope bus" in reason)

    def test_blocked_examples_are_not_called_failures(self):
        text = show.render(
            "cycle", dict(reproductions=5, verified=3, blocked=2, failed=0, folder="b")
        )
        self.assertIn("verified 3 of 5", text)
        self.assertIn("2 could not be checked", text)
        self.assertNotIn("failed", text)

    def test_queues(self):
        row = dict(
            id=1,
            name="LOCAL-01",
            state="CHECKED",
            sha256="ab",
            message=None,
            result=dict(evidence="cd"),
        )
        text = show.render(
            "study-list", [row, dict(row, state="FAILED", result=None, message="replay_failed")]
        )
        self.assertIn("studies/cd/index.html", text)
        self.assertIn("bin/oamd recheck-study", text)
        self.assertEqual(show.render("study-list", []), "The queue is empty.")
        self.assertEqual(show.render("rehearsal-next", dict(state="IDLE")), "Nothing is waiting.")
        row = dict(id=1, study_sha256="ab", state="QUEUED", message=None, result=None)
        self.assertIn("ab", show.render("rehearsal-enqueue", row))

    def test_unknown_results_are_still_readable(self):
        self.assertEqual(
            show.render("retract", dict(id="X", queued=None, published=False)),
            "  id         X\n  queued     -\n  published  no",
        )

    def test_colour_is_only_for_terminals(self):
        with patch.dict(os.environ, {"TERM": "xterm"}):
            os.environ.pop("NO_COLOR", None)
            self.assertEqual(show.paint("PASS all", "green", io.StringIO()), "PASS all")
            self.assertEqual(
                show.paint("NOT CHECKED: a", "yellow", Terminal()),
                "\033[1;33mNOT CHECKED\033[0m: a",
            )
            os.environ["NO_COLOR"] = "1"
            self.assertEqual(show.paint("PASS all", "green", Terminal()), "PASS all")

    def test_progress_clears_its_clock(self):
        for stream, clock in ((io.StringIO(), False), (Terminal(), True)):
            with show.Progress(stream) as say:
                say("Compiling.")
            self.assertIn("  0:00  Compiling.\n", stream.getvalue())
            self.assertEqual(stream.getvalue().endswith("\r\033[K"), clock)

    def test_failed_reason_is_printed_once(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            show.report("FAIL", str(published.Failed("odd \033[31mreason")), "red")
        self.assertEqual(err.getvalue(), "FAIL: odd \N{REPLACEMENT CHARACTER}[31mreason\n")


if __name__ == "__main__":
    unittest.main()
