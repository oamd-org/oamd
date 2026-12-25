"""Offline review of a general Lean edition. No publication or credential access."""

import datetime
import json
import re
from html import escape

from . import preflight, published, rehearsal, rehearsal_queue, snapshots, study
from .article import article
from .receipt import load_verified
from .study import digest, manifest, require

_HEX = re.compile(r"[0-9a-f]{64}")
_ID = re.compile(r"OAMD-([2-9][0-9]{3})-([0-9]{4})")
_FIELDS = {"id", "version", "date", "state", "reason", "previous"}
# Only these inputs cross from a reviewed private study into the proof bundle.
LEAN = {"lean/" + name for name in (*study.PINS, "Main.lean", "Audit.lean")}
DOCUMENTS = {
    "README.md", "AI_DISCLOSURE.md", "CITATION.cff", "LICENSE", "NOTICE",
    "paper/main.tex", "paper/main.pdf", "paper/index.html", "paper/references.bib",
    "derivations/README.md", "theorem_mapping.md", "novelty_assessment.md",
    "verification/README.md", "verification/review.md",
}
REVIEWS = {"rights", "attribution", "literature", "correspondence", "disclosure",
           "distribution", "clean_replay"}
PRIVATE = re.compile(rb"(?i)\bINV-[0-9]{6}\b|private[- ](?:preview|draft|study|replay|"
                     rb"rehearsal|candidate)|/home/|-----BEGIN [A-Z ]*PRIVATE KEY-----")


def encode(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()


def valid_digest(value):
    return isinstance(value, str) and _HEX.fullmatch(value) is not None


def check_history(rows, key):
    """Validate sequence and types. The predecessor digest is checked against the prior tree."""
    match = _ID.fullmatch(key) if isinstance(key, str) else None
    require(match and int(match[2]) and type(rows) is list and rows, "invalid history")
    last = None
    for i, row in enumerate(rows, 1):
        require(type(row) is dict and set(row) == _FIELDS and row["id"] == key
                and type(row["version"]) is int and row["version"] == i, "wrong revision")
        raw = row["date"]
        require(type(raw) is str and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", raw),
                "invalid date")
        date = datetime.date.fromisoformat(raw)
        if i == 1:
            require(date.year == int(match[1]) and row["state"] == "issued"
                    and row["reason"] == "" and row["previous"] is None, "invalid first issue")
        else:
            reason = row["reason"]
            require(last <= date and rows[i-2]["state"] != "retracted"
                    and row["state"] in ("corrected", "retracted")
                    and type(reason) is str and 0 < len(reason) <= 400
                    and reason == reason.strip() and reason.isprintable()
                    and valid_digest(row["previous"]), "invalid revision")
        last = date


def _log(data, expected):
    raw = data["verification.txt"]
    report = rehearsal.record(data["report.json"])
    require(digest(raw) == report["log_sha256"] and report["replay"] is True
            and (report["lean"], report["mathlib"]) == (rehearsal.VERSION, rehearsal.REV)
            and list(report["axioms"]) == list(expected)
            and preflight.check_log(data) == expected, "replay evidence differs")
    require(b"error:" not in raw and b"warning:" not in raw, "diagnostic in proof log")
    return raw


def proof(db, folder, pins):
    """Recover from independent pins under worker.lock. Return a strict allowlist."""
    require(type(pins) is dict and set(pins) == preflight.PINS
            and all(valid_digest(v) for v in pins.values()), "bad review pins")
    parent, seal = pins["study_sha256"], pins["seal_sha256"]
    plan, files, data = rehearsal_queue.recover(db, folder, parent, seal, pins["evidence"])
    _, key, _ = rehearsal_queue._parent(db, folder, parent)
    first = load_verified(folder / "studies" / key, key, rehearsal_queue.BASE)
    names = rehearsal.record(files["verification/axioms.json"])["axioms"]
    selected = {name: names[name] for name in plan["targets"]}
    output = {path: files[path] for path in LEAN}
    output["lean/Expanded.lean"] = data["Expanded.lean"]
    output["verification/build.log"] = _log(first, selected)
    output["verification/expanded.log"] = _log(data, names)
    for path in ("lean/Main.lean", "lean/Audit.lean", "lean/Expanded.lean"):
        study.screen(output[path])
    metadata = rehearsal.record(files["metadata.json"])
    tests = metadata["tests"]
    preflight.check_controls(tests, files, names)
    output.update({path: files[path] for path in tests})
    require(not any(PRIVATE.search(k.encode()) or PRIVATE.search(v)
                    for k, v in output.items()), "private proof material")
    report = dict(format="oamd-lean-proof-v1", lean=rehearsal.VERSION, mathlib=rehearsal.REV,
                  replay=True, targets=list(selected), axioms=names,
                  sha256={k: digest(output[k]) for k in sorted(output)})
    output["verification/report.json"] = encode(report)
    return dict(plan, tags=preflight.topic_tags(metadata)), output


def inventory(db, folder, pins):
    """Local audit only. Do not allocate public IDs or write research files."""
    require(type(pins) is list and 1 <= len(pins) <= 16, "bad review list")
    rows = []
    for item in pins:
        plan, files = proof(db, folder, item)
        report = rehearsal.record(files["verification/report.json"])
        rows.append(dict(id=plan["id"], proof_sha256=digest(manifest(files)),
                         targets=len(report["targets"]), declarations=len(report["axioms"]),
                         files=len(files), controls=sum(k.startswith("tests/") for k in files)))
    require(len({r["id"].casefold() for r in rows}) == len(rows), "duplicate study")
    return dict(scope="proof-inventory", studies=rows, release_ready=False, published=False)


def _previous(history, prior):
    if len(history) == 1:
        require(prior is None, "existing identifier")
        return
    require(type(prior) is dict and "metadata.json" in prior and prior.get("SHA256SUMS") == manifest(
        {k: v for k, v in prior.items() if k != "SHA256SUMS"}), "corrupt predecessor")
    meta = rehearsal.record(prior["metadata.json"])
    require(digest(prior["SHA256SUMS"]) == history[-1]["previous"]
            and meta.get("id") == history[0]["id"]
            and type(meta.get("version")) is int and meta["version"] == len(history) - 1
            and encode(meta.get("history")) == encode(history[:-1]),
            "unrelated revision history")


def assemble(db, folder, pins, history, documents, prior=None):
    """Build candidate bytes for an independent review. Never reuse a private wrapper."""
    require(type(history) is list and history and type(history[0]) is dict, "missing history")
    key = history[0].get("id")
    check_history(history, key)
    _previous(history, prior)
    plan, files = proof(db, folder, pins)
    require(type(documents) is dict and set(documents) == DOCUMENTS, "wrong document set")
    for path, raw in documents.items():
        require(type(raw) is bytes and raw.strip() and len(raw) <= 8 * study.MIB
                and not PRIVATE.search(raw), "invalid distribution file")
        if path == "paper/main.pdf":
            require(raw.startswith(b"%PDF-") and raw.rstrip().endswith(b"%%EOF"), "invalid PDF")
        else:
            require("\0" not in raw.decode(), "invalid text")
    files.update(documents)
    meta = dict(format="oamd-edition-v1", id=key, version=len(history), history=history,
                title=plan["title"], domain=plan["domain"], summary=plan["summary"],
                targets=plan["targets"], tags=plan["tags"], formal="replayed", human_reviewed=False,
                peer_reviewed=False, novelty="AI-assessed candidate",
                status=history[-1]["state"], date=history[-1]["date"])
    files["metadata.json"] = encode(meta)
    citation = files["CITATION.cff"].decode()
    version = f"{key}-v{len(history)}"
    require(re.findall(r"(?m)^version:[ \t]*([^\n]*)$", citation)
            in ([version], ['"' + version + '"']), "wrong citation")
    mapping = files["theorem_mapping.md"].decode()
    require(all(re.search(r"(?<![\w.])" + re.escape(t) + r"(?![\w.])", mapping)
                for t in plan["targets"]), "unmapped claim")
    body = article(files["paper/index.html"])
    title = escape(plan["title"])
    state = history[-1]
    notice = escape(state["state"] + " " + state["reason"])
    files["paper/index.html"] = (
        '<!doctype html><html lang="en"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; '
        'base-uri \'none\'"><title>' + title + '</title><body><header>'
        f'{key} · v{len(history)} · {notice}<p>AI-generated. No human or peer review. '
        'Lean checks only the mapped statements. Novelty remains uncertain.</p></header>'
    ).encode() + body + b"</body></html>"
    require(not any(PRIVATE.search(v) for v in files.values()), "private metadata")
    files["SHA256SUMS"] = manifest(files)
    return files


def validate(db, folder, pins, history, documents, prior, review, external_digest, evidence):
    """An independently retained decision binds the complete final file set. No transport."""
    require(type(review) is bytes and valid_digest(external_digest)
            and digest(review) == external_digest, "untrusted review")
    decision = rehearsal.record(review)
    require(set(decision) == {"format", "pins", "checks", "sha256"}
            and decision["format"] == "oamd-edition-review-v1"
            and decision["pins"] == pins and type(decision["checks"]) is dict
            and set(decision["checks"]) == REVIEWS
            and type(evidence) is dict and set(evidence) == REVIEWS
            and all(type(v) is bytes and 0 < len(v) <= study.MIB
                    and decision["checks"][k] == digest(v) for k, v in evidence.items()),
            "missing evidence")
    output = assemble(db, folder, pins, history, documents, prior)
    binding = digest(output["SHA256SUMS"])
    require(decision["sha256"] == binding, "different edition")
    for check, raw in evidence.items():
        result = rehearsal.record(raw)
        require(set(result) == {"check", "sha256", "verdict", "assessment"}
                and result["check"] == check and result["sha256"] == binding
                and result["verdict"] == "pass" and type(result["assessment"]) is str
                and result["assessment"].strip(), "failed or stale independent check")
    require(recheck(output) == binding, "unmatched fresh verification")
    return output


def recheck(files):
    """Execute both statement checks afresh, with the locked toolchain in isolation."""
    require(files["SHA256SUMS"] == manifest(
        {k: v for k, v in files.items() if k != "SHA256SUMS"}), "package changed")
    report = rehearsal.record(files["verification/report.json"])
    names, targets = report["axioms"], report["targets"]
    require(report["lean"] == rehearsal.VERSION and report["mathlib"] == rehearsal.REV
            and report["replay"] is True and report["format"] == "oamd-lean-proof-v1"
            and type(names) is dict and 0 < len(names) <= 128 and type(targets) is list
            and 0 < len(targets) == len(set(targets)) and set(targets) <= names.keys()
            and all(study.TARGET.fullmatch(n) and len(n) <= 180 for n in names),
            "invalid proof specification")
    paths = LEAN | {"lean/Expanded.lean", "verification/build.log", "verification/expanded.log"}
    paths.update(p for p in files if p.startswith("tests/"))
    require(report["sha256"] == {k: digest(files[k]) for k in paths}, "proof changed")
    for pin in study.PINS:
        require(files["lean/" + pin] == (study.formal.LEAN / pin).read_bytes(), "wrong lock")
    for path in ("lean/Main.lean", "lean/Audit.lean", "lean/Expanded.lean"):
        study.screen(files[path])
    for suffix, log, names in (("Audit", "build", report["targets"]),
                               ("Expanded", "expanded", list(report["axioms"]))):
        actual, raw = study.verify(files["lean/Main.lean"], files[f"lean/{suffix}.lean"], names)
        require(actual == {n: report["axioms"][n] for n in names}
                and raw == files[f"verification/{log}.log"], "fresh replay differs")
    return digest(files["SHA256SUMS"])


def recheck_directory(root, expected=None, say=lambda line: None):
    """Recheck a study folder under a trusted parent. No project code is imported."""
    from .tree import check_tree

    require(expected is None or valid_digest(expected),
            "the manifest digest must be 64 lower-case hex characters")
    require(root.is_absolute() and root.is_dir() and not root.is_symlink(),
            f"{root} is not a study folder")
    require((root / "SHA256SUMS").is_file(), "missing file: SHA256SUMS")
    sums = study.read_file(root / "SHA256SUMS", 65536)
    require(expected in (None, digest(sums)), "SHA256SUMS does not match the expected manifest digest")
    files = {"SHA256SUMS": sums}
    remaining = 32 * study.MIB
    for line in sums.decode("ascii").splitlines():
        sha, name = line.split("  ", 1)
        parts = name.split("/")
        require(valid_digest(sha) and len(parts) <= 9 and name not in files
                and len(files) < 256, "bad manifest entry")
        path = root
        for part in parts:
            require(study.SEGMENT.fullmatch(part) and not part.endswith("."), "bad path")
            path = path / part
            require(not path.is_symlink(), "link in path")
        require(path.is_file(), "missing file: " + name)
        data = study.read_file(path, min(8 * study.MIB, remaining))
        require(digest(data) == sha, "file differs from its manifest: " + name)
        remaining -= len(data)
        files[name] = data
    check_tree(root, files)
    require("metadata.json" in files, "missing file: metadata.json")
    meta = rehearsal.record(files["metadata.json"])
    if meta.get("format") != "oamd-edition-v1":
        return published.check(files, say)
    require(expected is not None, "this earlier layout needs --manifest-sha256")
    row = _entry(meta["id"], files, expected)
    report = rehearsal.record(files["verification/report.json"])
    require(meta["format"] == "oamd-edition-v1" and meta["targets"] == report["targets"],
            "unmatched edition targets")
    require(recheck(files) == expected, "replay mismatch")
    return dict(id=row["id"], version=row["version"], status=row["status"], sha256=expected,
                targets=report["targets"], declarations=len(report["axioms"]),
                scope="formal-replay-only", replay=True)


def _entry(key, files, binding):
    require(type(files) is dict and all(type(x) is bytes and x for x in files.values()),
            "invalid edition")
    payload = {k: v for k, v in files.items() if k != "SHA256SUMS"}
    require(files.get("SHA256SUMS") == manifest(payload) and digest(files["SHA256SUMS"]) == binding,
            "edition digest changed")
    controls = {k for k in files if k.startswith("tests/")}
    require(controls and set(payload) == DOCUMENTS | LEAN | controls | {
        "metadata.json", "lean/Expanded.lean", "verification/report.json",
        "verification/build.log", "verification/expanded.log",
    }, "unexpected package layout")
    meta = rehearsal.record(files["metadata.json"])
    preflight.topic_tags(meta)
    check_history(meta["history"], key)
    require(meta["id"] == key and type(meta["version"]) is int
            and meta["version"] == len(meta["history"])
            and meta["status"] == meta["history"][-1]["state"]
            and meta["date"] == meta["history"][-1]["date"], "wrong edition identity")
    return dict(meta, sha256=binding, path=f"research/{key}/")


def pair(previous, key, approved, editions, web, web_digest):
    """Stage one validated change against the previous trusted catalogue, without Git access.

    approved is the mapping of IDs to manifest digests retained by the controller
    after validate. The rendered pages have a separate externally reviewed digest.
    """
    require(type(previous) is list and type(approved) is dict and type(editions) is dict
            and set(editions) == set(approved) and key in editions, "unapproved catalogue")
    old = {row["id"]: row for row in previous}
    require(len(old) == len(previous) and set(old) | {key} == set(editions),
            "only one study may change")
    entries, records = [], {}
    for ident in sorted(editions):
        files = editions[ident]
        row = _entry(ident, files, approved[ident])
        before = old.get(ident)
        if ident != key:
            require(encode(row) == encode(before), "unrelated study changed")
        elif before is None:
            require(row["version"] == 1, "missing first issue")
        else:
            require(encode(row["history"][:-1]) == encode(before["history"])
                    and row["history"][-1]["previous"] == before["sha256"],
                    "wrong predecessor")
        entries.append(row)
        records.update({row["path"] + name: raw for name, raw in files.items()})
    revision = next(row["version"] for row in entries if row["id"] == key)
    tag = f"{key}-v{revision}"
    records["catalogue.json"] = encode(entries)
    expected = snapshots.PAGES | {"guide.html"} | {row["path"] + "index.html" for row in entries}
    require(set(web) == expected and web[".nojekyll"] == b""
            and all(type(v) is bytes and (v or k == ".nojekyll") for k, v in web.items())
            and not any(PRIVATE.search(v) for v in web.values())
            and digest(manifest(web)) == web_digest, "unexpected website")
    snapshot = dict(format="oamd-pair-v1", tag=tag, shadow=False,
                    sha256={k: digest(records[k]) for k in sorted(records)},
                    web_sha256={k: digest(web[k]) for k in sorted(web)})
    records["snapshot.json"] = encode(snapshot)
    pages = {**records, **web}
    records[".nojekyll"] = b""
    records["README.md"] = f"# OAMD research records\n\n{tag} · See catalogue.json\n".encode()
    snapshots.compare(records, pages, tag, shadow=False)
    return records, pages, tag
