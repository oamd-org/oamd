"""Offline-only rehearsal for sealed single-module studies. No publisher access."""

import json
import os
import re
import tempfile
from pathlib import Path

from . import delivery, sitecheck, study, website
from .formal_verification import ALLOWED, REV, VERSION
from .study import digest, read_file, require
from .tree import check_tree

DOCS = dict(paper="paper/main.pdf", mapping="theorem_mapping.md",
            review="verification/review.md", prior_work="novelty_assessment.md")
REQUIRED = set(DOCS.values()) | {
    "README.md", "metadata.json", "LICENSE", "CITATION.cff", "AI_DISCLOSURE.md",
    "paper/main.tex", "paper/index.html", "paper/references.bib", "derivations/README.md",
    "lean/Main.lean", "lean/Audit.lean", *("lean/" + name for name in study.PINS),
    "verification/README.md", "verification/build.log", "verification/axioms.json",
    "verification/replay.log", "verification/report.json",
}
EXTRA = (
    ("Expanded statement check", "Expanded.lean"),
    ("Statement review", "correspondence.txt"),
    ("Review record", "seal.json"),
    ("Manuscript source", "main.tex"),
    ("Licence terms", "license.txt"),
    ("AI disclosure", "disclosure.txt"),
)


def record(raw):
    obj = json.loads(raw.decode(), object_pairs_hook=study.unique_pairs)
    require(isinstance(obj, dict), "invalid record")
    return obj


def history(files, targets, source_sha, audit_sha):
    """Prior evidence identifies what to recheck. It cannot substitute for a new run."""
    full = record(files["verification/axioms.json"])
    old = record(files["verification/report.json"])
    for obj in (full, old):
        require(obj.get("replay") is True and obj.get("lean") == VERSION
                and obj.get("mathlib") == REV and obj.get("source_sha256") == source_sha,
                "wrong proof history")
    require(full.get("status") == "replayed" and old.get("scope") == "private-replay"
            and old.get("published") is False and old.get("audit_sha256") == audit_sha
            and old.get("log_sha256") == digest(files["verification/replay.log"]),
            "wrong prior replay")
    names = full.get("axioms")
    require(isinstance(names, dict) and 1 <= len(names) <= 128 and set(targets) <= names.keys(),
            "missing or excessive declarations")
    for name, deps in names.items():
        require(len(name) <= 180 and study.TARGET.fullmatch(name)
                and isinstance(deps, list) and all(type(x) is str and x in ALLOWED for x in deps)
                and deps == sorted(set(deps)), "invalid declaration or axioms")
    require(old.get("axioms") == {n: names[n] for n in targets}, "inconsistent target history")
    return names


def package(plan, files, audit):
    data = record(files["metadata.json"])
    tests = data.get("tests")
    require(isinstance(tests, list) and tests and all(
        isinstance(t, str) and t.startswith("tests/") for t in tests
    ) and len(set(tests)) == len(tests), "bad test paths")
    require(set(files) == REQUIRED.union(tests) and all(plan[k] == v for k, v in DOCS.items()),
            "unexpected archive layout")
    require(files["lean/Audit.lean"] == audit, "wrong embedded audit")
    source = digest(files["lean/Main.lean"])
    require(all(data.get(k) == plan[k] for k in ("id", "title", "domain", "summary", "audit_sha256"))
            and data.get("source_sha256") == source and data.get("theorems") == plan["targets"]
            and data.get("lean") == VERSION and data.get("mathlib") == REV, "metadata mismatch")
    require(all(data.get(k) is False for k in ("public_release", "human_reviewed", "peer_reviewed"))
            and data.get("status") == "private-preview" and data.get("novelty") == "AI-assessed candidate"
            and type(data.get("version")) is int and data["version"] > 0, "incorrect study status")
    return history(files, plan["targets"], source, digest(audit))


def prepare(raw, archive, audit, expanded, correspondence, seal, pin):
    """Validate all review bindings before accepting work and again before running it."""
    require(digest(seal) == pin, "wrong external review digest")
    review = record(seal)
    plan, files = study.validate(raw, archive, audit)
    expected = package(plan, files, audit)
    main = files["lean/Main.lean"]
    bindings = dict(plan_sha256=digest(raw), archive_sha256=digest(archive),
                    source_sha256=digest(main), audit_sha256=digest(audit),
                    manuscript_sha256=digest(files["paper/main.tex"]),
                    expanded_sha256=digest(expanded), correspondence_sha256=digest(correspondence))
    require(review == dict(scope="private-correspondence-v1", verdict="pass",
                           targets=plan["targets"], declarations=list(expected), **bindings),
            "review does not cover these inputs")
    require(correspondence.decode().strip() and expanded != audit
            and expanded.startswith(b"import Main\n")
            and len(re.findall(rb"(?m)^example ", expanded)) >= len(plan["targets"]),
            "incomplete statement review")
    study.screen(expanded)
    # A textual check catches omissions only. Independent review establishes correspondence.
    for name in plan["targets"]:
        require(re.search(r"(?<![\w.])" + re.escape(name) + r"(?![\w.'])", expanded.decode()),
                "target absent from expanded audit")
    return plan, files, expected, bindings


def rehearse(raw, archive, audit, expanded, correspondence, seal, pin, root):
    plan, files, expected, bindings = prepare(
        raw, archive, audit, expanded, correspondence, seal, pin)
    main = files["lean/Main.lean"]
    axioms, log = study.verify(main, expanded, list(expected))
    require(axioms == expected and log, "fresh proof evidence differs")
    output = render(raw, archive, audit, expanded, correspondence, seal, pin,
                    plan, files, expected, bindings, log)
    return install(output, root, pin, len(plan["targets"]), len(expected), digest(log))


def render(raw, archive, audit, expanded, correspondence, seal, pin,
           plan, files, expected, bindings, log):
    """Build the exact same files when recovering a pinned rehearsal after restart."""
    main = files["lean/Main.lean"]
    report = dict(scope="private-rehearsal", published=False, release_ready=False,
                  novelty="unresolved", human_reviewed=False, peer_reviewed=False,
                  replay=True, lean=VERSION, mathlib=REV, targets=plan["targets"],
                  axioms=expected, log_sha256=digest(log), seal_sha256=pin, **bindings)
    output = {
        "plan.json": raw, "study.zip": archive, "Main.lean": main, "Audit.lean": audit,
        "Expanded.lean": expanded, "correspondence.txt": correspondence, "seal.json": seal,
        "main.tex": files["paper/main.tex"], "paper.pdf": files[plan["paper"]],
        "license.txt": files["LICENSE"], "disclosure.txt": files["AI_DISCLOSURE.md"],
        "report.json": json.dumps(report, indent=2).encode(), "verification.txt": log,
        "index.html": study.page(plan, report, EXTRA), "style.css": website.CSS.encode(),
    }
    for key in ("mapping", "review", "prior_work"):
        output[key + ".txt"] = files[plan[key]]
    output["SHA256SUMS"] = study.manifest(output)
    return output


def install(output, root, pin, targets, declarations, log_sha256):
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    require(not root.is_symlink(), "symlink rehearsal root")
    dest = root / digest(output["SHA256SUMS"])
    with tempfile.TemporaryDirectory(dir=root) as temp:
        stage = Path(temp) / "stage"
        stage.mkdir(mode=0o700)
        for name, data in output.items():
            (stage / name).write_bytes(data)
        check_tree(stage, output)
        links = sitecheck.check_site(stage)
        pair = delivery.rehearse(output)
        if not os.path.lexists(dest):
            stage.rename(dest)
        check_tree(dest, output)
    return dict(preview=str(dest), links=links, evidence=dest.name, delivery=pair,
                targets=targets, declarations=declarations, published=False,
                release_ready=False, seal_sha256=pin, log_sha256=log_sha256)


def review_inputs(expanded, correspondence, seal, pin):
    return (read_file(expanded, 128 * 1024), read_file(correspondence, 128 * 1024),
            read_file(seal, 64 * 1024), pin)


def run(plan, archive, audit, expanded, correspondence, seal, pin, root):
    return rehearse(*study.inputs(plan, archive, audit),
                    *review_inputs(expanded, correspondence, seal, pin), root)
