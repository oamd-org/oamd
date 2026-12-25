import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from oamd import __main__ as cli
from oamd import edition, published, study
from oamd import formal_verification as formal

MAIN = b"-- no sorry here\ntheorem Small.one : 1 = 1 := rfl\n"
AUDIT = b"import Main\nexample : 1 = 1 := Small.one\n"
KEY = "OAMD-2026-0042"


def package(main=MAIN, audit=AUDIT, **changes):
    report = dict(id=KEY, ok=True, theorems=1, axioms={"Small.one": []},
                  source_sha256={"Main.lean": study.digest(main), "Audit.lean": study.digest(audit)})
    report.update(changes)
    files = {
        "metadata.json": json.dumps(dict(id=KEY, version=1, title="A small fact",
                                         status="published", targets=["Small.one"])).encode(),
        "verification/report.json": json.dumps(report).encode(),
        "verification/build.log": b"log",
        "lean/Main.lean": main,
        "lean/Audit.lean": audit,
    }
    for pin in study.PINS:
        files["lean/" + pin] = (formal.LEAN / pin).read_bytes()
    files["SHA256SUMS"] = study.manifest(files)
    return files


def lean(axioms=("propext",), theorems=("Small.one",)):
    """Stand in for the sandbox. The real one is exercised by hand and by qualification."""
    def step(command, files, keep=None):
        if keep:
            return b"compiled"
        if command[0] == "leanchecker":
            return "replaying Main with --fresh"
        return json.dumps(dict(axioms=axioms, theorems=theorems)) if "Axioms.lean" in files else ""
    return step


class PublishedTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / KEY

    def write(self, files):
        for name, data in files.items():
            (self.root / name).parent.mkdir(parents=True, exist_ok=True)
            (self.root / name).write_bytes(data)

    def check(self, files, step=None, ready=True):
        with patch.object(published, "step", side_effect=step or lean()) as run, \
                patch.object(published, "runner", return_value=dict(ready=ready, reason="none")):
            try:
                return published.check(files, lambda line: None)
            finally:
                self.steps = run.call_count

    def test_pass(self):
        result = self.check(package())
        self.assertEqual((result["theorems"], result["targets"], self.steps), (1, 1, 4))
        text = published.summary(result, False)
        self.assertTrue(text.startswith("PASS OAMD-2026-0042 version 1"))
        self.assertIn("not compared with the website", text)
        self.assertNotIn("not compared", published.summary(result, True))
        self.assertIn("5 theorems (1 written in Main.lean",
                      published.summary(dict(result, theorems=5), True))
        self.assertIn("status is retracted", published.summary(dict(result, status="retracted"), True))

    def test_records_are_compared_before_lean_runs(self):
        cases = [
            (package(ok=False), "successful check"),
            (package(id="OAMD-2026-0001"), "another study"),
            (package(source_sha256={}), "Lean files differ"),
            (package(main=b"theorem Small.one : 1 = 1 := by sorry"), "Main.lean: sorry"),
            (package(audit=AUDIT + b"axiom cheat : False"), "Audit.lean: axiom"),
            (package(axioms=[]), "malformed"),
            ({k: v for k, v in package().items() if k != "lean/Audit.lean"}, "missing file"),
            (dict(package(), **{"lean/lean-toolchain": b"other"}), "other Lean or Mathlib"),
        ]
        for files, reason in cases:
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
                self.check(files)
            self.assertEqual(self.steps, 0)

    def test_compiled_proof_is_compared(self):
        for step, reason in (
            (lean(axioms=("propext", "sorryAx")), "sorryAx"),
            (lean(theorems=("Small.two",)), "main results missing"),
            (lean(theorems=("Small.one", "Small.two")), "theorems differ"),
        ):
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
                self.check(package(), step)
        with self.assertRaises(published.NotChecked):
            self.check(package(), ready=False)
        self.assertEqual(self.steps, 0)

    def test_folder_must_match_its_manifest(self):
        self.write(package())
        with patch.object(published, "check", return_value="ran") as run:
            self.assertEqual(edition.recheck_directory(self.root), "ran")
            self.assertEqual(edition.recheck_directory(self.root, study.digest(
                (self.root / "SHA256SUMS").read_bytes())), "ran")
            run.reset_mock()
            with self.assertRaisesRegex(ValueError, "expected manifest digest"):
                edition.recheck_directory(self.root, "0" * 64)
            (self.root / "notes.txt").write_text("extra")
            with self.assertRaisesRegex(ValueError, "notes.txt"):
                edition.recheck_directory(self.root)
            (self.root / "notes.txt").unlink()
            (self.root / "verification/build.log").unlink()
            with self.assertRaisesRegex(ValueError, "missing file: verification/build.log"):
                edition.recheck_directory(self.root)
            run.assert_not_called()

    def test_command_accepts_a_relative_folder(self):
        self.write(package())
        relative = os.path.relpath(self.root)
        with patch.object(sys, "argv", ["oamd", "recheck-edition", "--record", relative]), \
                patch.dict(os.environ, {"OAMD_DATA": str(self.root.parent / "unused")}), \
                patch.object(published, "step", side_effect=lean()), \
                patch.object(published, "runner", return_value=dict(ready=True)), \
                patch.object(sys, "stderr"):
            self.assertTrue(cli.main().startswith("PASS"))

    def test_exit_codes(self):
        self.write(package())
        (self.root / "lean/Main.lean").write_bytes(MAIN + b" ")
        run = subprocess.run([sys.executable, "-m", "oamd", "recheck-edition", "--record",
                              str(self.root)], capture_output=True, text=True, cwd=formal.ROOT)
        self.assertEqual(run.returncode, 1)
        self.assertIn("FAIL: file differs from its manifest: lean/Main.lean", run.stderr)


if __name__ == "__main__":
    unittest.main()
