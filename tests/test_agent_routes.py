import json
import os
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]


class AgentRoutes(unittest.TestCase):
    def call(self, args, data, stdin=None, workers=None):
        e = os.environ.copy()
        e.pop("OAMD_WORKERS", None)
        e["OAMD_DATA"] = str(data)
        if workers is not None:
            e["OAMD_WORKERS"] = str(workers)
        return subprocess.run([str(ROOT/"bin"/"oamd"), *args], input=stdin, text=True, capture_output=True, env=e, timeout=15)

    def ok(self, args, data, stdin=None, workers=None):
        p = self.call([*args, "--json"], data, stdin, workers)
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout)

    @staticmethod
    def routes(doc):
        return doc["routes"]

    def test_default(self):
        with TemporaryDirectory() as t:
            d = Path(t)
            defaults = self.ok(["models"], d)
            self.assertEqual((defaults["mode"], defaults["source"]), ("solo", "default"))
            roles = ["screen", "derive", "review", "code"]
            self.assertEqual(defaults["routes"], dict.fromkeys(roles, "research"))
            for role in ("screen", "derive", "review", "code"):
                prompt = f"unique prompt {role}"
                self.ok(["enqueue", "--job", "EX", "--role", role], d, prompt)
                c = self.ok(["claim"], d)
                self.assertEqual(c["job"], "EX")
                self.assertEqual(c["role"], role)
                self.assertEqual(c["provider"], "research")
                self.assertEqual(c["prompt"], prompt)
                self.ok(["complete", "--ticket", str(c["ticket"]), "--model", "local"], d, f"unique answer {role}")
                self.assertEqual(self.ok(["pending"], d), [])
            self.assertEqual(self.ok(["pending"], d), [])

    def test_worker_routes(self):
        with TemporaryDirectory() as t:
            d = Path(t)
            (d/"workers.toml").write_text('[routes]\nscreen = "research"\nderive = "research"\nreview = "referee"\ncode = "builder"\n')
            cfg = self.ok(["models"], d)
            self.assertEqual((cfg["mode"], cfg["source"]), ("delegated", "workers.toml"))
            p = "review prompt"
            self.ok(["enqueue", "--job", "EX", "--role", "review"], d, p)
            self.assertNotEqual(self.call(["claim"], d).returncode, 0)
            c = self.ok(["claim", "--provider", "referee"], d)
            self.assertEqual((c["job"], c["role"], c["provider"], c["prompt"]), ("EX", "review", "referee", p))
            self.ok(["complete", "--ticket", str(c["ticket"]), "--model", "local"], d, "answer")
            self.assertEqual(self.ok(["pending"], d), [])
            self.assertEqual(self.routes(self.ok(["models"], d)), {"screen":"research","derive":"research","review":"referee","code":"builder"})
            with TemporaryDirectory() as t2:
                alt = Path(t2)/"workers.toml"
                alt.write_text('[routes]\nscreen = "research"\nderive = "research"\nreview = "research"\ncode = "research"\n')
                cfg = self.ok(["models"], d, workers=alt)
                self.assertEqual((cfg["mode"], cfg["source"]), ("solo", "OAMD_WORKERS"))
                self.assertEqual(set(cfg["routes"].values()), {"research"})
                alt.write_text("[routes]")
                self.assertNotEqual(self.call(["models"], d, workers=alt).returncode, 0)
            (d/"workers.toml").write_text("[routes]")
            self.assertNotEqual(self.call(["models"], d).returncode, 0)
            (d/"workers.toml").unlink()
            self.assertEqual(self.ok(["models"], d)["mode"], "solo")


if __name__ == "__main__":
    unittest.main()
