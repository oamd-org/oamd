"""Private, content-addressed replay of reviewed single-module research archives."""

import hashlib
import io
import json
import os
import re
import stat
import tempfile
import zipfile
import zlib
from html import escape
from pathlib import Path

from . import formal_verification as formal
from . import sitecheck, website

MIB = 1024 * 1024
MAX_ARCHIVE = 16 * MIB
PINS = ("lean-toolchain", "lakefile.toml", "lake-manifest.json")
SEGMENT = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,126}")
TARGET = re.compile(r"[a-zA-Z_][a-zA-Z0-9_]*(?:[.][a-zA-Z_][a-zA-Z0-9_]*)*")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read_file(path, limit):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        require(stat.S_ISREG(info.st_mode) and 0 < info.st_size <= limit, "bad input size or type")
        data = stream.read(limit + 1)
        require(len(data) == info.st_size, "input changed while reading")
        return data


def manifest(files):
    return "".join(f"{digest(files[k])}  {k}\n" for k in sorted(files)).encode()


def unpack(blob):
    """Never extract arbitrary paths, invoke Lake from an archive or follow a link."""
    require(0 < len(blob) <= MAX_ARCHIVE, "invalid archive size")
    files = {}
    seen = set()
    prefix = None
    total = 0
    try:
        with zipfile.ZipFile(io.BytesIO(blob)) as archive:
            require(1 <= len(archive.filelist) <= 256, "bad member count")
            for item in archive.infolist():
                parts = item.filename.split("/")
                require(2 <= len(parts) <= 10 and all(
                    SEGMENT.fullmatch(s) and not s.endswith(".") for s in parts
                ), "bad member name")
                prefix = prefix or parts[0]
                require(parts[0] == prefix and item.orig_filename == item.filename,
                        "mixed or invalid paths")
                key = "/".join(parts[1:])
                require(key.casefold() not in seen, "duplicate member")
                seen.add(key.casefold())
                mode = stat.S_IFMT(item.external_attr >> 16)
                require(mode in (0, stat.S_IFREG) and not item.flag_bits & 1, "unsupported entry")
                require(item.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED),
                        "unsupported compression")
                total += item.file_size
                require(0 < item.file_size <= 8 * MIB and total <= 32 * MIB, "member too large")
                files[key] = archive.read(item)
                require(len(files[key]) == item.file_size, "member size mismatch")
    except (zipfile.BadZipFile, EOFError, RuntimeError, zlib.error) as exc:
        raise ValueError("unreadable package") from exc
    supplied = files.pop("SHA256SUMS", None)
    require(supplied == manifest(files), "wrong manifest")
    require(0 < len(files.get("lean/Main.lean", b"")) <= MIB, "missing or oversized module")
    for name in PINS:
        require(files.get("lean/" + name) == (formal.LEAN / name).read_bytes(),
                "dependency pin mismatch")
    return files


def unique_pairs(items):
    obj = dict(items)
    require(len(items) == len(obj), "duplicate plan key")
    return obj


def validate(raw, archive, audit):
    require(0 < len(raw) <= 64 * 1024 and 0 < len(audit) <= 128 * 1024, "bad input size")
    plan = json.loads(raw, object_pairs_hook=unique_pairs)
    fields = {"title", "summary", "id", "domain", "archive_sha256", "audit_sha256",
              "paper", "mapping", "review", "prior_work", "targets"}
    require(isinstance(plan, dict) and set(plan) == fields, "bad study plan")
    for key in fields - {"targets"}:
        value = plan[key]
        require(isinstance(value, str) and value.strip() == value and value.isprintable()
                and 0 < len(value) <= (1500 if key == "summary" else 240), "bad study field")
    require(SEGMENT.fullmatch(plan["id"]), "invalid study id")
    require(plan["archive_sha256"] == digest(archive) and plan["audit_sha256"] == digest(audit),
            "unreviewed input digest")
    names = plan["targets"]
    require(isinstance(names, list) and 1 <= len(names) <= 128 and all(
        isinstance(n, str) and len(n) <= 180 and TARGET.fullmatch(n) for n in names
    ) and len(set(names)) == len(names), "bad target list")
    require(audit.startswith(b"import Main\n") and re.search(rb"(?m)^example ", audit),
            "missing separate check")
    files = unpack(archive)
    for source in (audit, files["lean/Main.lean"]):
        screen(source)
    require(files.get(plan["paper"], b"").startswith(b"%PDF-"), "missing paper")
    docs = [plan[f] for f in ("mapping", "review", "prior_work")]
    require(len(set(docs)) == 3, "documents must be distinct")
    for doc in docs:
        require(doc.endswith((".md", ".txt")) and files.get(doc, b"").strip(), "missing document")
        files[doc].decode("utf-8")
    return plan, files


def screen(source, name="the Lean source"):
    # Early diagnostics only. An arbitrary metaprogram cannot be qualified by text filters.
    word = re.search(
        r"\b(sorry|sorryAx|admit|axiom|native_decide|run_cmd|unsafe|"
        r"implemented_by|extern|initialize|elab_rules|macro_rules)\b",
        source.decode("utf-8"),
    )
    require(not word, f"unsupported Lean declaration in {name}: {word and word[0]}")


def audited(names, output):
    rows = output.strip().splitlines()
    require(len(rows) == len(names), "missing or extra axiom row")
    result = {}
    for name, line in zip(names, rows, strict=True):
        prefix = f"'{name}' "
        require(line.startswith(prefix), "wrong declaration")
        text = line[len(prefix):]
        require(re.fullmatch(r"depends on axioms: \[[^\]]*\]|does not depend on any axioms", text),
                "malformed axiom list")
        result[name] = formal.audit("'oamd_main' " + text)
    return result


def verify(main, audit, names):
    """Use the installed toolchain only. Discard everything except the compiled module."""
    log = []
    commands = ("import Main\n" + "".join(f"#print axioms {n}\n" for n in names)).encode()
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        (work / "Main.lean").write_bytes(main)
        run = formal.isolated(work, log)
        run(["lean", "-o", "Main.olean", "Main.lean"])
        obj = read_file(work / "Main.olean", formal.FILE_BYTES)
    # Reset the writable sandbox for each step. No generated build scripts or plugins.
    def run_clean(args, name=None, src=None):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            (work / "Main.olean").write_bytes(obj)
            if name:
                (work / name).write_bytes(src)
            return formal.isolated(work, log)(args)

    run_clean(["lean", "Audit.lean"], "Audit.lean", audit)
    axioms = audited(names, run_clean(["lean", "Names.lean"], "Names.lean", commands))
    replay = run_clean(["leanchecker", "--fresh", "-v", "Main"])
    require("replaying Main with --fresh" in replay, "incomplete replay")
    return axioms, "\n".join(log).encode()


def page(plan, report, extra_links=()):
    links = [
        ("Paper (PDF)", "paper.pdf"), ("Reproduction archive", "study.zip"),
        ("Lean source", "Main.lean"), ("Separate check", "Audit.lean"),
        ("Theorem map", "mapping.txt"), ("Independent assessment", "review.txt"),
        ("Literature comparison", "prior_work.txt"), ("Fresh evidence", "report.json"),
        ("Build and replay log", "verification.txt"), ("Replay plan", "plan.json"),
        ("File digests", "SHA256SUMS"),
    ]
    links.extend(extra_links)
    items = "".join(f'<li><a href="{path}">{label}</a></li>' for label, path in links)
    names = "".join(f"<li><code>{escape(n)}</code></li>" for n in plan["targets"])
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width"><meta name="robots" content="noindex">
<title>{escape(plan['title'])} · OAMD</title><link rel="stylesheet" href="style.css">
<header><b>OAMD</b> Private research preview</header><main>
<section class="hero"><p>{escape(plan['domain'])} · {escape(plan['id'])}</p>
<h1>{escape(plan['title'])}</h1><p>{escape(plan['summary'])}</p></section>
<p class="notice">Unpublished AI research. Human and peer review are unconfirmed.
Lean replay checks formal declarations. The separate check and literature comparison
require independent inspection. Novelty and significance remain open.</p>
<section class="grid"><article><h2>Research files</h2><ul>{items}</ul></article>
<article><h2>Replayed in Lean</h2><p>{escape(report['lean'])}</p><ul>{names}</ul>
<p>Mathlib <code>{escape(report['mathlib'])}</code></p></article></section>
</main><footer>Open Autonomous Mathematical Discovery</footer></html>""".encode()


def inputs(plan_path, archive_path, audit_path):
    raw = read_file(plan_path, 64 * 1024)
    archive = read_file(archive_path, MAX_ARCHIVE)
    audit = read_file(audit_path, 128 * 1024)
    return raw, archive, audit


def study(plan_path, archive_path, audit_path, root):
    return study_bytes(*inputs(plan_path, archive_path, audit_path), root)


def study_bytes(raw, archive, audit, root):
    plan, files = validate(raw, archive, audit)
    main = files["lean/Main.lean"]
    axioms, log = verify(main, audit, plan["targets"])
    report = dict(scope="private-replay", published=False, replay=True, lean=formal.VERSION,
                  mathlib=formal.REV, axioms=axioms, source_sha256=digest(main),
                  archive_sha256=digest(archive), audit_sha256=digest(audit),
                  plan_sha256=digest(raw), log_sha256=digest(log))
    evidence = {"plan.json": raw, "study.zip": archive, "Audit.lean": audit, "Main.lean": main,
                "verification.txt": log, "report.json": json.dumps(report, indent=2).encode(),
                "paper.pdf": files[plan["paper"]], "index.html": page(plan, report),
                "style.css": website.CSS.encode()}
    for field in ("mapping", "review", "prior_work"):
        evidence[field + ".txt"] = files[plan[field]]
    evidence["SHA256SUMS"] = manifest(evidence)
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    dest = root / digest(evidence["SHA256SUMS"])
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        stage = Path(tmp) / "result"
        stage.mkdir()
        for name, data in evidence.items():
            (stage / name).write_bytes(data)
        links = sitecheck.check_site(stage)
        if dest.exists():
            require(not dest.is_symlink() and {p.name for p in dest.iterdir()} == set(evidence)
                    and all(read_file(dest / k, MAX_ARCHIVE) == v for k, v in evidence.items()),
                    "stored preview changed")
        else:
            stage.rename(dest)
    return dict(preview=str(dest), links=links, targets=len(axioms), **report)
