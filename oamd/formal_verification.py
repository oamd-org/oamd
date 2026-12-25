"""The verifier regenerates the entire source from a constrained specification."""

import ast
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import tomllib
from pathlib import Path

import sympy as sp

from .discovery import ROOT, certificate, reproduction

LEAN = ROOT / "lean"
VERSION = (LEAN / "lean-toolchain").read_text().strip()
REV = tomllib.loads((LEAN / "lakefile.toml").read_text())["require"][0]["rev"]
ALLOWED = {"propext", "Classical.choice", "Quot.sound"}
# These stop runaway processes. They play no part in deciding whether a proof is valid.
# A fresh replay repeats every imported Mathlib proof and can need several minutes.
CPU_SECONDS = 3600
WALL_SECONDS = 3600
FILE_BYTES = 64 * 1024 * 1024
# What Lean can read to import a module. In the pinned Mathlib every module has all of these.
PARTS = (".olean", ".olean.server", ".olean.private", ".ir.sig", ".ir")
# The top of a Lean file: blanks, comments, `module`, `prelude` and the imports.
HEADER = re.compile(
    r"\s+|--.*|/-[\s\S]*?-/|(?:module|prelude)\b|"
    r"(?:public\s+)?(?:meta\s+)?import\s+(?:all\s+)?(\w+(?:\.\w+)*)"
)


class Stopped(ValueError):
    """The system killed a step, usually at a time or memory limit. This is no verdict."""


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def imports(source):
    """Return the names on the import lines at the top of a Lean file."""
    names, at = [], 0
    while part := HEADER.match(source, at):
        names += filter(None, part.groups())
        at = part.end()
    return names


def reach(names):
    """Follow imports through Mathlib and its packages. Map each module to its compiled files."""
    pinned = json.loads((LEAN / "lake-manifest.json").read_text())["packages"]
    packages = [str(LEAN / ".lake/packages" / p["name"]) for p in pinned]
    todo, seen, found = list(names), set(names), {}
    while todo:
        name = todo.pop()
        path = name.replace(".", "/")
        home = next((p for p in packages if os.path.isdir(f"{p}/{path.partition('/')[0]}")), None)
        if home is None:
            continue  # It belongs to Lean itself or does not exist.
        found[name] = f"{home}/.lake/build/lib/lean/{path}"
        if os.path.isfile(source := f"{home}/{path}.lean"):
            new = set(imports(Path(source).read_text(errors="replace"))) - seen
            seen |= new
            todo += new
    return found


def gaps(names=None):
    """List the modules that these imports need and that are not completely installed.

    Without names, look at the whole installation. bin/bootstrap installs what Mathlib itself
    imports, so only that can be missing. Any other name does not exist or is never installed.
    """
    whole = reach(["Mathlib"])
    needed = whole if names is None else whole.keys() & reach(names).keys()
    return sorted(
        name
        for name in needed
        if not all(
            os.path.isfile(whole[name] + part) and os.path.getsize(whole[name] + part)
            for part in PARTS
        )
    )


def incomplete(modules):
    more = f" and {len(modules) - 1} more" if len(modules) > 1 else ""
    return f"part of the installed Mathlib is missing: {modules[0]}{more}. Run bin/bootstrap again."


def algebra(text, variables):
    """Independently parse the emitted elementary formula without executing it."""

    def visit(node):
        if isinstance(node, ast.Name) and node.id in variables:
            return sp.Symbol(node.id, real=True)
        if isinstance(node, ast.Constant) and type(node.value) is int:
            return sp.Integer(node.value)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            return -visit(node.operand)
        if isinstance(node, ast.BinOp):
            a, b = visit(node.left), visit(node.right)
            if isinstance(node.op, ast.Add):
                return a + b
            if isinstance(node.op, ast.Sub):
                return a - b
            if isinstance(node.op, ast.Mult):
                return a * b
            if isinstance(node.op, ast.Div) and b.is_Integer and b != 0:
                return a / b
            if isinstance(node.op, ast.Pow) and b.is_Integer and 0 <= b <= 4:
                return a**b
        raise ValueError("unsupported formula")

    return visit(ast.parse(text.strip().replace("^", "**"), mode="eval").body)


def correspondence(item):
    # The main proposition has universal real binders and no hypotheses.
    header, formal = item["lean_statement"].split(", ", 1)
    variables = header.removeprefix("∀ ").removesuffix(" : ℝ").split()
    prefix = "For all real " + ", ".join(variables) + ", "
    if not item["statement"].startswith(prefix):
        raise ValueError("quantifier mismatch")
    written = item["statement"][len(prefix) :].removesuffix(".")
    if "≤" in formal:
        right, left = formal.split("≤")
        a, b = written.split(">=")
        prefix = "∀ c : ℝ, 1 < c → ∃ x y z : ℝ, "
        optimal = item.get("optimal_lean", "")
        if variables != ["x", "y", "z"] or not optimal.startswith(prefix):
            raise ValueError("multiplier quantifier mismatch")
        lhs, rhs = optimal[len(prefix) :].split(" < c * ")
        for formal_side, prose_side in ((lhs, a), (rhs, b)):
            if sp.expand(algebra(formal_side, variables) - algebra(prose_side, variables)) != 0:
                raise ValueError("multiplier side mismatch")
    else:
        left, right = formal.split("=")
        a, b = written.split("=")
    for x, y in [(left, a), (right, b)]:
        if sp.expand(algebra(x, variables) - algebra(y, variables)) != 0:
            raise ValueError("side mismatch")


def canonical(item):
    if item["kind"] == "reproduction" and item["id"] == "PATH-01":
        from .discovery import PATH_SPEC

        if item["spec"] != PATH_SPEC:
            raise ValueError("wrong path specification")
        spec = certificate(PATH_SPEC)
    elif item["kind"] == "reproduction":
        spec = reproduction(int(item["id"].split("-")[1]) - 1)
        if spec["id"] != item["id"]:
            raise ValueError("unknown benchmark")
    else:
        spec = certificate(item["spec"])
    for field in (
        "statement",
        "lean_statement",
        "tactic",
        "derivation",
        "optimal_statement",
        "optimal_lean",
        "optimal_tactic",
    ):
        if spec.get(field) != item.get(field):
            raise ValueError("specification mismatch: " + field)
    correspondence(item)
    imports = "import Mathlib.Basic.Real.Basic\nimport Mathlib.Tactic.Ring\nimport Mathlib.Tactic.Positivity\n"
    body = f"theorem oamd_main : {spec['lean_statement']} := by\n  {spec['tactic']}\n"
    if "optimal_lean" in spec:
        imports += "import Mathlib.Tactic.Linarith\n"
        body += (
            f"\ntheorem oamd_optimal : {spec['optimal_lean']} := by\n  {spec['optimal_tactic']}\n"
        )
    return imports + "\n" + body


def audit_source(item):
    source = (
        "import Main\nexample : "
        + item["lean_statement"]
        + " := oamd_main\n#print axioms oamd_main\n"
    )
    if item.get("optimal_lean"):
        source += (
            "example : " + item["optimal_lean"] + " := oamd_optimal\n#print axioms oamd_optimal\n"
        )
    return source


def named_audits(text, optimal):
    names = ["oamd_main", "oamd_optimal"] if optimal else ["oamd_main"]
    lines = [line for line in text.splitlines() if line.strip()]
    if len(lines) != len(names):
        raise ValueError("unexpected number of axiom reports")
    results = {}
    for name, line in zip(names, lines, strict=True):
        if not line.startswith(f"'{name}' "):
            raise ValueError("unexpected axiom target")
        results[name] = audit(line.replace(f"'{name}'", "'oamd_main'", 1))
    return results


def audit(text):
    matches = re.findall(
        r"'oamd_main' (?:depends on axioms:\s*\[([^\]]*)\]|does not depend on any axioms)", text
    )
    if len(matches) != 1:
        raise ValueError("missing or ambiguous axiom report")
    axioms = {v.strip() for v in matches[0].split(",") if v.strip()}
    if not axioms <= ALLOWED:
        raise ValueError("unapproved axiom")
    return sorted(axioms)


def validate(item, source):
    if source != canonical(item):
        raise ValueError("noncanonical proof or declaration")


def isolated(work, log, warnings=False):
    """Return a function that runs one command in the sandbox.

    Any warning fails the check unless `warnings` is set. A placeholder always fails it.
    """
    tool = Path.home() / ".elan/toolchains" / VERSION.replace("/", "--").replace(":", "---")
    packages = LEAN / ".lake/packages"
    if not (tool / "bin/leanchecker").is_file() or not (tool / "bin/lean").is_file():
        raise FileNotFoundError("pinned Lean and leanchecker unavailable. Run bin/bootstrap.")
    manifest = LEAN / "lake-manifest.json"
    if not manifest.exists() or not (packages / "mathlib/.lake/build/lib/lean/Mathlib").is_dir():
        raise FileNotFoundError("pinned Mathlib cache unavailable. Run bin/bootstrap.")
    pinned = json.loads(manifest.read_text())["packages"]
    if not any(p["name"] == "mathlib" and p["rev"] == REV for p in pinned):
        raise ValueError("wrong Mathlib revision")
    base = [
        # RLIMIT_NPROC counts every thread of this UID, including unrelated jobs.
        # Scope the task count and aggregate memory to this invocation instead.
        "/usr/bin/systemd-run",
        "--user",
        "--scope",
        "--quiet",
        "--property=TasksMax=96",
        "--property=MemoryMax=6G",
        "--property=CPUQuota=200%",
        "/usr/bin/prlimit",
        f"--cpu={CPU_SECONDS}",
        f"--fsize={FILE_BYTES}",
        "--nofile=256",
        "--",
        "/usr/bin/bwrap",
        "--unshare-all",
        "--die-with-parent",
        "--new-session",
        "--cap-drop",
        "ALL",
        "--clearenv",
        "--ro-bind",
        "/usr",
        "/usr",
        "--symlink",
        "usr/lib",
        "/lib",
        "--symlink",
        "usr/lib64",
        "/lib64",
        "--dev",
        "/dev",
        "--proc",
        "/proc",
        "--tmpfs",
        "/tmp",
        "--ro-bind",
        str(tool),
        "/lean",
        "--bind",
        str(work),
        "/work",
        "--chdir",
        "/work",
        "--setenv",
        "HOME",
        "/tmp",
        "--setenv",
        "PATH",
        "/lean/bin:/usr/bin",
        "--setenv",
        "LEAN_NUM_THREADS",
        "2",
    ]
    paths = ["/work"]
    for p in pinned:
        name = p["name"]
        if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
            raise ValueError("bad dependency")
        repo = packages / name
        if not repo.is_dir():
            raise FileNotFoundError(incomplete([name]))
        head = subprocess.check_output(
            ["git", "-C", str(repo), "rev-parse", "HEAD"], text=True, timeout=10
        ).strip()
        if head != p["rev"]:
            raise ValueError("dependency revision differs from manifest")
        lib = repo / ".lake/build/lib/lean"
        if lib.is_dir():
            paths.append("/deps/" + name)
            base.extend(["--ro-bind", str(lib), paths[-1]])
    base.extend(["--setenv", "LEAN_PATH", ":".join(paths), "--remount-ro", "/"])

    def invoke(cmd):
        # Read this first. Once Lean has run, the proof may have changed the folder.
        source, needed = work / cmd[-1], []
        if source.suffix == ".lean" and source.is_file():
            needed = imports(source.read_text(errors="replace"))
        with tempfile.TemporaryFile() as out:
            r = subprocess.run(
                base + cmd,
                stdin=subprocess.DEVNULL,
                stdout=out,
                stderr=subprocess.STDOUT,
                timeout=WALL_SECONDS,
                env={"PATH": "/usr/bin:/bin", "XDG_RUNTIME_DIR": f"/run/user/{os.getuid()}"},
                cwd=work,
            )
            out.seek(0)
            text = out.read(250000).decode(errors="replace")
        log.extend(["$ " + " ".join(cmd), text, f"exit {r.returncode}"])
        warned = "warning:" in text and not (warnings and "sorry" not in text)
        if r.returncode or warned or "error:" in text:
            detail = next((line.strip() for line in text.splitlines() if line.strip()), "no output")
            # 137 and 152 are how the shell reports a kill and a processor-time limit.
            if r.returncode in (-9, -24, 137, 152):
                raise Stopped(f"{cmd[0]} was stopped before it finished (exit {r.returncode}). "
                              "A time or memory limit was probably reached.")
            # An interrupted installation leaves gaps in Mathlib. They say nothing about the proof.
            if r.returncode and needed and (lost := gaps(needed)):
                raise FileNotFoundError(incomplete(lost))
            raise ValueError(
                f"isolated check failed: {cmd[0]} (exit {r.returncode}): {detail[:300]}"
            )
        return text

    return invoke


def run(work, log):
    invoke = isolated(work, log)
    invoke(["lean", "-o", "Main.olean", "Main.lean"])
    output = invoke(["lean", "Audit.lean"])
    audits = named_audits(output, "#print axioms oamd_optimal" in (work / "Audit.lean").read_text())
    axioms = sorted(set().union(*audits.values()))
    replay = invoke(["leanchecker", "--fresh", "-v", "Main"])
    if "replaying Main with --fresh" not in replay:
        raise ValueError("no replay evidence")
    return axioms, output


def verify(dest, item):
    src = dest / "lean"
    records = dest / "verification"
    for d in [src, records]:
        d.mkdir(parents=True, exist_ok=True)
    for name in ("lean-toolchain", "lakefile.toml", "lake-manifest.json"):
        if (LEAN / name).exists():
            shutil.copyfile(LEAN / name, src / name)
    log = []
    output = ""
    report = dict(status="failed", axioms=[], lean=VERSION, mathlib=REV, replay=False)
    try:
        text = canonical(item)
        (src / "Main.lean").write_text(text)
        (src / "Audit.lean").write_text(audit_source(item))
        validate(item, (src / "Main.lean").read_text())
        report.update(source_sha256=digest(src / "Main.lean"), specification_match=True)
        with tempfile.TemporaryDirectory() as tmp:
            for name in ["Main.lean", "Audit.lean"]:
                shutil.copyfile(src / name, Path(tmp) / name)
            axioms, output = run(Path(tmp), log)
        audits = named_audits(output, bool(item.get("optimal_lean")))
        if sorted(set().union(*audits.values())) != axioms:
            raise ValueError("inconsistent named audit")
        report.update(
            named_axioms=audits,
            status="verified",
            axioms=axioms,
            replay=True,
            reason="Lean accepted the declared type and leanchecker replayed the proof.",
        )
    except (FileNotFoundError, Stopped, subprocess.TimeoutExpired) as exc:
        report.update(status="blocked", reason=str(exc))
    except (KeyError, ValueError, OSError, subprocess.SubprocessError) as exc:
        report.update(reason=str(exc))
    (records / "build.log").write_text("\n".join(log + [report["reason"]]) + "\n")
    (records / "axioms.log").write_text(output or "No successful axiom audit. See build.log.\n")
    (records / "report.json").write_text(json.dumps(report, indent=2))
    (src / "README.md").write_text("""Use the pinned Lean toolchain with elan. In this folder run
`lake update` only if the manifest is missing, then `lake exe cache get`,
`lake build Main`, `lake env lean Audit.lean`, and
`lake env leanchecker --fresh -v Main`. Compare the recorded axiom list,
source digest and manuscript mapping. Replay uses the Lean kernel again.
""")
    return report


def negative_checks():
    """Exercise real Lean failure modes during installation qualification."""
    attacks = [
        ("placeholder", "theorem oamd_main : True := by sorry", "True", "warning:"),
        (
            "custom axiom",
            "axiom injected : False\ntheorem oamd_main : False := injected",
            "False",
            "unapproved axiom",
        ),
        ("weakened", "theorem oamd_main : True := True.intro", "False", "error:"),
        ("failed", "theorem oamd_main : False := True.intro", "False", "error:"),
    ]
    results = {}
    for label, decl, goal, expected in attacks:
        log = []
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            (work / "Main.lean").write_text(decl + "\n")
            (work / "Audit.lean").write_text(
                f"import Main\nexample : {goal} := oamd_main\n#print axioms oamd_main\n"
            )
            try:
                run(work, log)
            except ValueError as exc:
                if expected not in "\n".join([*log, str(exc)]):
                    raise
                results[label] = "rejected"
            else:
                raise ValueError("unsafe verifier accepted " + label)
    return results
