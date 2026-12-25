"""Compile a draft in the sandbox, to help write a proof. This never counts as evidence."""

import json
import tempfile
from pathlib import Path

from . import formal_verification as formal
from . import published
from .study import MIB, read_file


def attempt(command, files, keep=None):
    """Run one command in its own sandbox. Return whether it ended well, its text and a file."""
    log = []
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        for name, data in files.items():
            (work / name).write_bytes(data)
        run = formal.isolated(work, log, warnings=True)
        try:
            run(command)
        except formal.Stopped:
            raise
        except ValueError:
            pass  # A rejected draft is an ordinary result here. The log says what is wrong.
        text, code = log[1:3]
        kept = keep and (work / keep).is_file() and read_file(work / keep, formal.FILE_BYTES)
        return code == "exit 0" and "error:" not in text, text.strip(), kept


def compile_draft(main, audit=None):
    state = published.runner()
    if not state["ready"]:
        raise published.NotChecked(f"the Lean sandbox is not ready. {state['reason']}")
    source = read_file(main, MIB)
    restated = read_file(audit, MIB) if audit else None
    accepted, output, compiled = attempt(
        ["lean", "-o", "Main.olean", "Main.lean"], {"Main.lean": source}, "Main.olean"
    )
    result = dict(accepted=accepted, output=output, theorems=[], axioms=[], audit=None,
                  complete=False, scope="draft-only")
    if not (accepted and compiled):
        return result
    traced, text, _ = attempt(["lean", "Axioms.lean"], {"Main.olean": compiled,
                                                        "Axioms.lean": published.QUERY.encode()})
    if not traced:
        raise ValueError("the axioms could not be traced: " + text[:300])
    result.update(json.loads(text))
    if restated is not None:
        good, text, _ = attempt(["lean", "Audit.lean"],
                                {"Main.olean": compiled, "Audit.lean": restated})
        result["audit"] = dict(accepted=good, output=text)
    unfinished = "sorry" in output or (restated is not None and "sorry" in text)
    result["complete"] = (set(result["axioms"]) <= formal.ALLOWED and not unfinished
                          and (restated is None or result["audit"]["accepted"]))
    return result
