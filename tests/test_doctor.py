import subprocess
import unittest
from unittest.mock import patch

from oamd import __main__ as cli


class DoctorTests(unittest.TestCase):
    def test_reports_the_sandbox_result(self):
        with patch.object(cli.formal, "isolated", return_value=lambda cmd: "Lean (version 4)\n"):
            self.assertEqual(cli.proof_runner(), dict(ready=True, lean="Lean (version 4)"))
        for error in (FileNotFoundError("no toolchain"), ValueError("no user session"),
                      subprocess.TimeoutExpired("lean", 300)):
            with self.subTest(error=error), patch.object(cli.formal, "isolated", side_effect=error):
                result = cli.proof_runner()
                self.assertFalse(result["ready"])
                self.assertIn(str(error), result["reason"])

    def test_replay_timeout_is_not_a_verdict(self):
        def slow():
            raise subprocess.TimeoutExpired("lean", 300)

        with self.assertRaisesRegex(RuntimeError, "says nothing about the proof"):
            cli.replay(slow)


if __name__ == "__main__":
    unittest.main()
