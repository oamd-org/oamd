"""A gap in the installed Mathlib is no verdict on a proof, and it never excuses a wrong one."""

import contextlib
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from oamd import __main__ as cli
from oamd import formal_verification as formal
from oamd import published, show
from oamd.discovery import ROOT
from tests.test_published import package

# A tiny Mathlib with one package. Nothing imports Helper.Unused, so it is never installed.
SOURCES = {
    "mathlib/Mathlib": "module -- the root\n\npublic import Mathlib.Card\nimport Mathlib.Other\n",
    "mathlib/Mathlib/Card": "/- Copyright\nimport Helper.Unused -/\nmodule\n\n"
                            "public meta import Helper.Used -- why\nimport all Lean.Elab\n\n"
                            "/-! Usage:\nimport Helper.Unused\n-/\n",
    "mathlib/Mathlib/Other": "module\n",
    "helper/Helper/Used": "module\n",
    "helper/Helper/Unused": "module\n",
}
CARD, OTHER = "mathlib/Mathlib/Card", "mathlib/Mathlib/Other"
PROOF = "import Mathlib.Card\ntheorem Small.one : 1 = 1 := rfl\n"
GONE = ("Main.lean:1:0: error: object file '/deps/mathlib/Mathlib/Card.olean' "
        "of module Mathlib.Card does not exist\n")
WRONG = "Main.lean:2:30: error: Type mismatch\n"
NO_SESSION = "Failed to connect to user scope bus via local transport: No data available\n"


class Gaps(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.lean = self.root / "lean"
        self.packages = self.lean / ".lake/packages"
        for name, text in SOURCES.items():
            self.write(self.packages / (name + ".lean"), text)
            if name != "helper/Helper/Unused":
                for part in formal.PARTS:
                    self.write(self.compiled(name, part), "compiled")
        pins = [dict(name="mathlib", rev=formal.REV), dict(name="helper", rev="1")]
        self.write(self.lean / "lake-manifest.json", json.dumps(dict(packages=pins)))
        for name in ("lean-toolchain", "lakefile.toml"):
            shutil.copy(formal.LEAN / name, self.lean)
        tool = formal.VERSION.replace("/", "--").replace(":", "---")
        for name in ("lean", "leanchecker"):
            self.write(self.root / ".elan/toolchains" / tool / "bin" / name, "")
        for target, name, value in (
            (formal, "LEAN", self.lean),
            (Path, "home", lambda: self.root),
            (formal.subprocess, "check_output",
             lambda cmd, **_: formal.REV if cmd[2].endswith("mathlib") else "1"),
        ):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def write(self, path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def compiled(self, name, part=".olean"):
        package, module = name.split("/", 1)
        return self.packages / package / ".lake/build/lib/lean" / (module + part)

    @contextlib.contextmanager
    def says(self, text, code, rewrite=None, starts=True):
        """Stand in for the sandbox. Lean starts, and then answers every step like this."""
        def run(cmd, stdout, cwd, **_):
            version = starts and cmd[-1] == "--version"
            if rewrite:
                (cwd / "Main.lean").write_text(rewrite)
            stdout.write(b"Lean (version 4)" if version else text.encode())
            return subprocess.CompletedProcess(cmd, 0 if version else code)

        with patch.object(formal.subprocess, "run", run):
            yield

    def check(self, source, text, code=1, rewrite=None):
        with tempfile.TemporaryDirectory() as tmp, self.says(text, code, rewrite):
            (Path(tmp) / "Main.lean").write_text(source)
            return formal.isolated(Path(tmp), [])(["lean", "-o", "Main.olean", "Main.lean"])

    def start(self, *words):
        out, err = io.StringIO(), io.StringIO()
        with patch.object(sys, "argv", ["oamd", *words]), \
                patch.dict("os.environ", {"OAMD_DATA": str(self.root / "data")}), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            return cli.start(), out.getvalue(), err.getvalue()

    def test_every_needed_file_is_looked_for(self):
        self.assertEqual(formal.gaps(), [])
        for name, module in ((CARD, "Mathlib.Card"), ("mathlib/Mathlib", "Mathlib"),
                             ("helper/Helper/Used", "Helper.Used")):
            for part in formal.PARTS:
                path = self.compiled(name, part)
                with self.subTest(path=path.name):
                    path.write_text("")
                    self.assertEqual(formal.gaps(), [module])
                    path.unlink()
                    self.assertEqual(formal.gaps(), [module])
                    self.assertEqual(formal.gaps(["Mathlib.Other"]), [])
                path.write_text("compiled")
        self.assertEqual(formal.gaps(), [])
        # Mathlib itself imports this module, so it exists even if its source is gone as well.
        (self.packages / (CARD + ".lean")).unlink()
        self.compiled(CARD).unlink()
        self.assertEqual((formal.gaps(), formal.gaps(["Mathlib.Card"])), (["Mathlib.Card"],) * 2)

    def test_a_gap_is_not_a_failed_proof(self):
        for name, part, source, text in (
            (CARD, ".olean", PROOF, GONE),
            (CARD, ".ir", PROOF, "Main.lean:1:0: error: failed to open file '/deps/...Card.ir'"),
            ("helper/Helper/Used", ".olean", "/- A note. -/\nimport Lean\nimport Mathlib\n",
             "Main.lean:1:0: error: unknown module prefix 'Helper'"),
        ):
            path = self.compiled(name, part)
            path.unlink()
            with self.subTest(path=path.name), self.assertRaisesRegex(
                    FileNotFoundError, r"^part of the installed Mathlib is missing: [\w.]+\. "
                                       r"Run bin/bootstrap again\.$"):
                self.check(source, text)
            path.write_text("compiled")
        shutil.rmtree(self.packages / "helper")
        with self.assertRaisesRegex(FileNotFoundError, "is missing: helper. Run bin/bootstrap"):
            self.check(PROOF, GONE)

    def test_a_gap_never_excuses_a_wrong_proof(self):
        missing = "import Mathlib.Fake\n"
        unused = "import Helper.Unused\n"
        for gap in (None, OTHER):
            if gap:
                self.compiled(gap).unlink()
            for source, text, code in (
                (PROOF, WRONG, 1),
                (PROOF, GONE, 1),  # The proof prints this itself. The file is there.
                (PROOF, "", 139),
                (missing, GONE.replace("Card", "Fake"), 1),
                (unused, "Main.lean:1:0: error: object file '/deps/helper/Helper/Unused.olean'", 1),
                ("theorem a : 1 = 2 := rfl\n", GONE.replace("Card", "Other"), 1),
            ):
                with self.subTest(gap=gap, source=source, text=text), self.assertRaisesRegex(
                        ValueError, "isolated check failed"):
                    self.check(source, text, code)
        # A proof that changes its own imports while it runs gains nothing.
        with self.assertRaisesRegex(ValueError, "isolated check failed"):
            self.check(PROOF, WRONG, rewrite="import Mathlib.Other\n")
        self.compiled(CARD).unlink()
        with self.assertRaisesRegex(ValueError, "isolated check failed"):
            self.check(PROOF, "Main.lean:2:8: warning: declaration uses `sorry`", 0)

    def test_a_missing_source_file_is_a_failure(self):
        self.compiled(CARD).unlink()
        with tempfile.TemporaryDirectory() as tmp, self.says("no such file or directory", 1):
            with self.assertRaisesRegex(ValueError, "isolated check failed"):
                formal.isolated(Path(tmp), [])(["lean", "Audit.lean"])

    def test_a_gap_does_not_matter_if_lean_accepts(self):
        self.compiled(CARD, ".ir.sig").unlink()
        self.assertEqual(self.check(PROOF, "", 0), "")

    def test_verdict_of_a_study(self):
        study = self.root / "study"
        for name, data in package(main=PROOF.encode()).items():
            self.write(study / name, data.decode())
        with self.says(WRONG, 1):
            code, out, err = self.start("recheck", str(study), "--json")
            self.assertEqual((code, json.loads(out)["verdict"]), (1, "FAIL"))
            self.assertIn("FAIL: isolated check failed: lean (exit 1): Main.lean:2:30", err)
        self.compiled(CARD).unlink()
        with self.says(GONE, 1):
            code, out, err = self.start("recheck", str(study), "--json")
            self.assertEqual((code, json.loads(out)["verdict"]), (2, "NOT CHECKED"))
            self.assertIn("NOT CHECKED: part of the installed Mathlib is missing: Mathlib.Card. "
                          "Run bin/bootstrap again. This says nothing about the study.", err)
            code, out, err = self.start("try-lean", str(study / "lean/Main.lean"))
            self.assertEqual((code, out), (2, ""))
            self.assertIn("This says nothing about the draft.", err)

    def test_no_user_session(self):
        study = self.root / "study"
        for name, data in package(main=PROOF.encode()).items():
            self.write(study / name, data.decode())
        cause = "There is no usable systemd user session. " + NO_SESSION.strip()
        with self.says(NO_SESSION, 1, starts=False), patch.object(show, "ROOT", self.root):
            code, out, err = self.start("recheck", str(study), "--json")
            self.assertEqual((code, json.loads(out)["verdict"]), (2, "NOT CHECKED"))
            self.assertIn(cause, json.loads(out)["reason"])
            self.assertIn(f"{cause}. This says nothing about the study.\n", err)
            self.assertIn("The closed sandbox\nof a coding agent often has none", err)
            self.assertIn("\n  python3 scripts/replay.py 42\n", err)
            self.assertIn("does not have OAMD's own sandbox", err)
            self.assertNotIn("export PATH", err)
            self.write(self.root / ".cache/tools/usr/bin/lake", "")
            self.assertIn(f'\n  export PATH="{self.root}/.cache/tools/usr/bin:$PATH"\n',
                          self.start("recheck", str(study))[2])
            code, out, _ = self.start("doctor")
            self.assertEqual(code, 1)
            self.assertIn(f"Reason: {cause}\n", out)
            self.assertIn("\n  python3 scripts/replay.py 10\n", out)
            code, out, _ = self.start("doctor", "--json")
            self.assertEqual((code, json.loads(out)["proof_runner"]["ready"]), (1, False))
            # A study that is wrong without running Lean is still wrong.
            self.write(study / "lean/Main.lean", PROOF + " ")
            code, _, err = self.start("recheck", str(study))
            self.assertEqual(code, 1)
            self.assertNotIn("replay.py", err)

    def test_the_other_way_is_only_for_published_studies(self):
        for name, number in (("OAMD-2026-0003", "3"), ("OAMD-2026-0120", "120"),
                             ("OAMD-2027-0001", "OAMD-2027-0001"), ("LOCAL-01", None),
                             ("OAMD-2026-0003; true", None), (["OAMD-2026-0003"], None)):
            self.write(self.root / "metadata.json", json.dumps(dict(id=name)))
            with self.subTest(name=name):
                text = show.direct(NO_SESSION, self.root)
                self.assertEqual(text != "", number is not None)
                if number:
                    self.assertIn(f"\n  python3 scripts/replay.py {number}\n", text)
        self.write(self.root / "metadata.json", "[]")
        self.assertEqual(show.direct(NO_SESSION, self.root), "")
        self.assertEqual(show.direct("no Lean"), "")

    def test_doctor(self):
        with self.says("", 0):
            code, out, _ = self.start("doctor")
            self.assertEqual(code, 0)
            self.assertRegex(out, r"ok +Lean .*\n +ok +Mathlib +complete\n")
            self.assertIn("\nReady. ", out)
            self.compiled(CARD).unlink()
            self.compiled(OTHER).unlink()
            code, out, _ = self.start("doctor")
            self.assertEqual(code, 1)
            self.assertRegex(out, r"ok +Lean .*\n +failed +Mathlib +incomplete\n")
            self.assertIn("\nNot ready. ", out)
            self.assertIn("Reason: part of the installed Mathlib is missing: Mathlib.Card and 1 "
                          "more. Run bin/bootstrap again.", out)
            state = json.loads(self.start("doctor", "--json")[1])["proof_runner"]
            self.assertEqual((state["ready"], state["lean"]), (False, "Lean (version 4)"))
            # The gate still trusts a rejection, because a study may not need what is missing.
            self.assertTrue(published.runner()["ready"])
            self.assertFalse(published.could_not_run(ValueError("isolated check failed: " + WRONG)))
        with patch.object(published, "runner", return_value=dict(ready=False, reason="no Lean")):
            self.assertNotIn("Mathlib", self.start("doctor")[1])


class Bootstrap(unittest.TestCase):
    """Run the real script with stand-ins for the programs it calls."""

    def launch(self, broken, *words, elan="tools"):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for folder in {"bin", "lean", "tools", elan}:
                (root / folder).mkdir(parents=True)
            shutil.copy(ROOT / "bin/bootstrap", root / "bin")
            for name in ("lean-toolchain", "lake-manifest.json"):
                shutil.copy(ROOT / "lean" / name, root / "lean")
            for name in ("bin/oamd", "tools/git", "tools/curl", "tools/bwrap", "tools/uv",
                         "tools/systemd-run", f"{elan}/elan", f"{elan}/lake"):
                (root / name).write_text('#!/bin/sh\necho "${0##*/} $*" >> "$CALLS"\n'
                                         'case "$*" in *"$BROKEN") exit 1 ;; esac\n')
                (root / name).chmod(0o755)
            run = subprocess.run(
                [str(root / "bin/bootstrap"), *words], capture_output=True, text=True, timeout=60,
                env=dict(PATH=f"{root / 'tools'}:/usr/bin:/bin", HOME=tmp, BROKEN=broken,
                         CALLS=str(root / "calls")))
            calls = (root / "calls").read_text().splitlines() if (root / "calls").exists() else []
            self.assertNotIn("export", run.stderr)
            return run, [line.rpartition("lake exe ")[2] for line in calls]

    def test_every_file_is_unpacked_again(self):
        # `cache get` skips a module that was only half unpacked, so it cannot repair a gap.
        run, calls = self.launch(broken="nothing")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(calls[-3:], ["cache get-", "cache unpack!", "oamd doctor"])

    def test_an_interrupted_installation_says_what_to_do(self):
        for broken in ("cache get-", "cache unpack!"):
            with self.subTest(broken=broken):
                run, calls = self.launch(broken)
                self.assertEqual((run.returncode, calls[-1]), (1, broken))
                self.assertIn("Mathlib is not complete. Run bin/bootstrap again.", run.stderr)

    def test_no_user_session_stops_before_the_download(self):
        session = "systemd-run --user --scope --quiet true"
        run, calls = self.launch(session.partition(" ")[2])
        self.assertEqual((run.returncode, run.stdout, calls), (1, "", [session]))
        self.assertIn("no usable systemd user session", run.stderr)
        self.assertIn("The closed sandbox of a coding agent often has no such session", run.stderr)
        self.assertIn("Nothing was downloaded.", run.stderr)
        # The script cannot ask Python for this text, so compare the two.
        for line in show.direct(NO_SESSION).splitlines():
            if line.startswith(("  git", "  cd", "  python3")):
                self.assertIn(f"\n  {line}\n", run.stderr)
        self.assertIn("does not have OAMD's own sandbox", run.stderr)
        run, calls = self.launch(session.partition(" ")[2], "--anyway")
        self.assertEqual((calls[0], calls[-1]), (session, "oamd doctor"))
        self.assertIn("Installing all the same.", run.stderr)
        self.assertNotIn("Nothing was downloaded.", run.stderr)

    def test_not_ready_is_not_a_success(self):
        run, calls = self.launch("doctor")
        self.assertEqual((run.returncode, calls[-1]), (1, "oamd doctor"))

    def test_the_line_that_makes_lake_known(self):
        self.assertNotIn("export PATH", self.launch("nothing")[0].stdout)
        for broken, code in (("nothing", 0), ("doctor", 1)):
            run, _ = self.launch(broken, elan=".cache/tools/usr/bin")
            self.assertEqual(run.returncode, code)
            self.assertRegex(
                run.stdout, r'\n  export PATH="/.*/\.cache/tools/usr/bin:\$PATH"\n$')

    def test_an_unknown_option_changes_nothing(self):
        run, calls = self.launch("nothing", "--force")
        self.assertEqual((run.returncode, calls), (2, []))
        self.assertIn("Usage: bin/bootstrap [--anyway]", run.stderr)


if __name__ == "__main__":
    unittest.main()
