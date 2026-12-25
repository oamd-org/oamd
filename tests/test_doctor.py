import subprocess
import unittest
from unittest.mock import patch

from oamd import __main__ as cli
from oamd import formal_verification as formal
from oamd import published


class DoctorTests(unittest.TestCase):
    def test_reports_the_sandbox_result(self):
        with patch.object(formal, "isolated", return_value=lambda cmd: "Lean (version 4)\n"):
            self.assertEqual(published.runner(), dict(ready=True, lean="Lean (version 4)"))
        for error in (FileNotFoundError("no toolchain"), ValueError("no user session"),
                      subprocess.TimeoutExpired("lean", 300)):
            with self.subTest(error=error), patch.object(formal, "isolated", side_effect=error):
                result = published.runner()
                self.assertFalse(result["ready"])
                self.assertIn(str(error), result["reason"])

    def test_an_interrupted_check_is_not_a_failure(self):
        for error in (subprocess.TimeoutExpired("lean", 300), formal.Stopped("killed"),
                      FileNotFoundError("no toolchain"), OSError("disk quota exceeded")):
            def stop(error=error):
                raise error

            with self.subTest(error=error), self.assertRaises(published.NotChecked):
                cli.replay(stop)


if __name__ == "__main__":
    unittest.main()
