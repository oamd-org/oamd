import hashlib
import json
import unittest

from oamd.rehearsal import history, VERSION, REV


class HistoryTests(unittest.TestCase):
    S = "a" * 64
    A = "b" * 64
    L = hashlib.sha256(b"ok").hexdigest()

    def files(self, am, rm):
        return {"verification/axioms.json": json.dumps(am).encode(),
                "verification/report.json": json.dumps(rm).encode(),
                "verification/replay.log": b"ok"}

    def base(self):
        ax = {"Foo.bar": ["propext"], "Foo.baz": ["Classical.choice"], "Foo.extra": ["Quot.sound"]}
        am = {"status": "replayed", "lean": VERSION, "mathlib": REV, "replay": True,
              "source_sha256": self.S, "axioms": ax}
        rm = {"scope": "private-replay", "published": False, "replay": True,
              "lean": VERSION, "mathlib": REV, "source_sha256": self.S,
              "audit_sha256": self.A, "log_sha256": self.L,
              "axioms": {"Foo.bar": ["propext"], "Foo.baz": ["Classical.choice"]}}
        return am, rm, ["Foo.bar", "Foo.baz"]

    def test_success(self):
        am, rm, targets = self.base()
        got = history(self.files(am, rm), targets, self.S, self.A)
        self.assertEqual(list(got.items()), list(am["axioms"].items()))

    def test_mutations(self):
        C = "c" * 64
        cases = [
            ("unsafe name", lambda a, r, t: a["axioms"].update({"Foo bad": ["propext"]})),
            ("unsafe report name", lambda a, r, t: r["axioms"].update({"Foo\nbar": ["propext"]})),
            ("missing target", lambda a, r, t: r["axioms"].pop("Foo.baz")),
            ("missing declaration", lambda a, r, t: a["axioms"].pop("Foo.baz")),
            ("undeclared target", lambda a, r, t: t.append("Foo.missing")),
            ("unsupported axiom", lambda a, r, t: a["axioms"].__setitem__("Foo.bar", ["sorryAx"])),
            ("unsupported report axiom", lambda a, r, t: r["axioms"].__setitem__("Foo.bar", ["sorryAx"])),
            ("axioms source sha", lambda a, r, t: a.__setitem__("source_sha256", C)),
            ("report source sha", lambda a, r, t: r.__setitem__("source_sha256", C)),
            ("audit sha", lambda a, r, t: r.__setitem__("audit_sha256", C)),
            ("log sha", lambda a, r, t: r.__setitem__("log_sha256", C)),
            ("axioms replay false", lambda a, r, t: a.__setitem__("replay", False)),
            ("report replay false", lambda a, r, t: r.__setitem__("replay", False)),
            ("replay int", lambda a, r, t: a.__setitem__("replay", 1)),
            ("published int", lambda a, r, t: r.__setitem__("published", 0)),
            ("published true", lambda a, r, t: r.__setitem__("published", True)),
            ("scope", lambda a, r, t: r.__setitem__("scope", "public")),
            ("status", lambda a, r, t: a.__setitem__("status", "pending")),
            ("stale lean", lambda a, r, t: a.__setitem__("lean", "0.0.0")),
            ("stale report lean", lambda a, r, t: r.__setitem__("lean", "0.0.0")),
            ("stale mathlib", lambda a, r, t: r.__setitem__("mathlib", "stale")),
        ]
        for name, mutate in cases:
            with self.subTest(name=name):
                am, rm, targets = self.base()
                mutate(am, rm, targets)
                with self.assertRaises(ValueError):
                    history(self.files(am, rm), targets, self.S, self.A)
