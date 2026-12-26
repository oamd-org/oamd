"""Check a published study from its files alone. Nothing inside the study is trusted."""

import json
import re
import subprocess
import tempfile
from pathlib import Path

from . import formal_verification as formal
from .study import PINS, TARGET, digest, read_file, require, screen, unique_pairs

REQUIRED = ("metadata.json", "verification/report.json", "lean/Main.lean", "lean/Audit.lean",
            *("lean/" + pin for pin in PINS))
QUERY = """import Lean
open Lean

/-- Load `Main` as data, so none of its syntax is active here. Follow every constant it
declares down to the axioms, reading the proofs themselves instead of any saved summary. -/
def report : IO Unit := do
  let env ← importModules #[{ module := `Main }] {}
  let some main := env.getModuleIdx? `Main | throw <| IO.userError "Main not found"
  let own := env.header.moduleData[main.toNat]!.constNames
  let mut todo := own
  let mut seen : Std.HashSet Name := {}
  let mut axioms : Array Name := #[]
  while !todo.isEmpty do
    let name := todo.back!
    todo := todo.pop
    if seen.contains name then continue
    seen := seen.insert name
    let some info := env.find? name | throw <| IO.userError s!"unknown constant {name}"
    if info.isAxiom then axioms := axioms.push name
    todo := todo ++ info.type.getUsedConstants
    if let some value := info.value? (allowOpaque := true) then
      todo := todo ++ value.getUsedConstants
    if let .inductInfo type := info then todo := todo ++ type.ctors.toArray
  let theorems := own.filter fun name =>
    !name.isInternal && (env.find? name).any fun info => info matches .thmInfo _
  let names (list : Array Name) := toJson (list.map toString)
  IO.println (Json.mkObj [("axioms", names axioms), ("theorems", names theorems)]).compress

#eval report
"""


class Failed(RuntimeError):
    """The study does not pass."""


class NotChecked(RuntimeError):
    """The check could not run or finish here. This is no verdict on the study."""


def runner():
    """Start the pinned Lean inside the real sandbox. Tool paths alone cannot show it works."""
    try:
        with tempfile.TemporaryDirectory() as tmp:
            version = formal.isolated(Path(tmp), [])(["lean", "--version"]).strip()
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        reason = str(error)
        if "user scope bus" in reason:  # This comes from systemd-run. Lean did not start.
            reason = "There is no usable systemd user session. " + reason.split("): ", 1)[-1]
        return dict(ready=False, reason=reason)
    return dict(ready=True, lean=version)


def installation():
    """The runner, and whether the whole of Mathlib is there. One study needs only a part of it."""
    state = runner()
    if state["ready"] and (lost := formal.gaps()):
        state.update(ready=False, reason=formal.incomplete(lost))
    return state


def could_not_run(error):
    """Tell a step that could not run or finish from a proof that Lean rejected."""
    if isinstance(error, (formal.Stopped, OSError, subprocess.TimeoutExpired)):
        return True
    # A missing user session or a refused sandbox looks like a failed command.
    return str(error).startswith("isolated check failed") and not runner()["ready"]


def step(command, files, keep=None):
    """Run one command in its own empty sandbox."""
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        for name, data in files.items():
            (work / name).write_bytes(data)
        text = formal.isolated(work, [], warnings=True)(command)
        return read_file(work / keep, formal.FILE_BYTES) if keep else text


def names_in(value):
    return (type(value) is list and value and len(value) == len(set(map(str, value)))
            and all(type(name) is str for name in value))


def check(files, say):
    """Return a summary, or raise ValueError with the reason the study does not pass."""
    for name in REQUIRED:
        require(name in files, "missing file: " + name)
    meta, report = (json.loads(files[name], object_pairs_hook=unique_pairs)
                    for name in ("metadata.json", "verification/report.json"))
    require(type(meta) is dict and type(report) is dict and type(report.get("axioms")) is dict
            and names_in(meta.get("targets")) and all(map(TARGET.fullmatch, meta["targets"])),
            "metadata.json or verification/report.json is malformed")
    main, audit = files["lean/Main.lean"], files["lean/Audit.lean"]
    require(report.get("id") == meta.get("id"), "report.json belongs to another study")
    require(report.get("ok") is True, "report.json does not record a successful check")
    require(report.get("source_sha256") == {"Main.lean": digest(main), "Audit.lean": digest(audit)},
            "the Lean files differ from those recorded in report.json")
    for pin in PINS:
        require(files["lean/" + pin] == (formal.LEAN / pin).read_bytes(),
                f"lean/{pin} names other Lean or Mathlib versions than this copy of OAMD")
    # Text screening gives early, readable errors. The axiom query below is the real test of Main.
    # Audit's examples leave no compiled record to query, so its comments are screened as well.
    screen(re.sub(rb"/-.*?-/|--[^\n]*", b"", main, flags=re.S), "Main.lean")
    screen(audit, "Audit.lean")
    say("Files match the study's own records.")

    state = runner()
    if not state["ready"]:
        raise NotChecked(f"the Lean sandbox is not ready. {state['reason']}")
    say("Compiling the proofs.")
    compiled = step(["lean", "-o", "Main.olean", "Main.lean"], {"Main.lean": main}, "Main.olean")
    say("Checking the main results against their separate restatement in Audit.lean.")
    step(["lean", "Audit.lean"], {"Main.olean": compiled, "Audit.lean": audit})
    say("Tracing every theorem to its axioms.")
    found = json.loads(step(["lean", "Axioms.lean"],
                            {"Main.olean": compiled, "Axioms.lean": QUERY.encode()}))
    extra = sorted(set(found["axioms"]) - formal.ALLOWED)
    require(not extra, "non-standard axioms or placeholders: " + ", ".join(extra)[:300])
    theorems = set(found["theorems"])
    missing = sorted(set(meta["targets"]) - theorems)
    require(not missing, "main results missing from the Lean proof: " + ", ".join(missing)[:300])
    require(theorems == set(report["axioms"]), "the theorems differ from those listed in report.json")
    say("Replaying every proof in a fresh Lean kernel, Mathlib's included.\n"
        "This is the slow step. It can take ten minutes or more.")
    text = step(["leanchecker", "--fresh", "-v", "Main"], {"Main.olean": compiled})
    require("replaying Main with --fresh" in text, "the kernel replay left no record")
    say("Finished.")
    return dict(id=meta["id"], version=meta.get("version"), title=meta.get("title"),
                status=meta.get("status"), files=len(files) - 1, theorems=len(theorems),
                written=report.get("theorems"),
                targets=len(meta["targets"]), axioms=sorted(found["axioms"]), replay=True,
                sha256=digest(files["SHA256SUMS"]))


def summary(result, compared):
    count = f"{result['theorems']} theorems"
    if result["written"] != result["theorems"]:
        count += f" ({result['written']} written in Main.lean, the rest generated by Lean)"
    lines = [
        f"PASS {result['id']} version {result['version']}: {result['title']}",
        f"  All {result['files']} files match SHA256SUMS.",
        f"  Lean accepted all {count},\n"
        f"  including the {result['targets']} main results. A fresh kernel replay agreed.",
        "  Axioms used: " + (", ".join(result["axioms"]) or "none") + ".",
        "",
        "This does not show that the result is new or that the written text is right.",
    ]
    if result["status"] != "published":
        lines.append(f"The study's status is {result['status']}. Read its README before using it.")
    if not compared:
        lines.append(
            "These files were not compared with the website. To do that, add\n"
            "--manifest-sha256 with this study's sha256sums value from\n"
            "https://oamd-org.github.io/catalogue.json. This copy has the value\n"
            + result["sha256"])
    return "\n".join(lines)
