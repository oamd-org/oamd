"""Assemble pinned private studies into a disposable archive and a browsable mirror."""
import json
import os
import re
import tempfile
from html import escape
from pathlib import Path

from . import rehearsal, rehearsal_queue, shadow, sitecheck, study, website
from .article import article
from .study import digest, manifest, require
from .tree import check_tree

PINS = {"study_sha256", "seal_sha256", "evidence"}
EXTRA = {"lean/Expanded.lean": "Expanded.lean",
         "verification/correspondence.md": "correspondence.txt",
         "verification/seal.json": "seal.json", "verification/expanded.json": "report.json",
         "verification/expanded.log": "verification.txt", "verification/plan.json": "plan.json",
         "study.zip": "study.zip"}
LINKS = {"Read the proof": "paper/index.html", "Download PDF": "paper/main.pdf",
         "Derivation": "derivations/README.md", "Lean source": "lean/Main.lean",
         "Expanded statements": "lean/Expanded.lean", "Theorem map": "theorem_mapping.md",
         "Correspondence": "verification/correspondence.md", "Axiom audit": "verification/expanded.json",
         "Replay log": "verification/expanded.log", "Prior work": "novelty_assessment.md",
         "AI disclosure": "AI_DISCLOSURE.md", "Terms": "LICENSE", "Citation": "CITATION.cff",
         "Pinned source ZIP": "study.zip", "File digests": "SHA256SUMS"}
NOTICE = ("Private candidate · AI-generated · no human or peer review. Lean checked the listed "
          "statements. Novelty, significance and the written interpretation remain uncertain. "
          "No public release or licence clearance.")


def encode(value):
    return (json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode()


def page(title, body, base=""):
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width"><meta name="robots" content="noindex">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'self'; base-uri 'none'">
<title>{escape(title)} · OAMD</title><link rel="stylesheet" href="{base}style.css">
<header><a href="{base}index.html">OAMD</a> Open Autonomous Mathematical Discovery</header>
<main>{body}</main><footer>Private collection · verification rehearsal</footer></html>""".encode()


def check_log(data):
    report = rehearsal.record(data["report.json"])
    log = data["verification.txt"].decode()
    parts = log.split("\nexit 0\n")
    require(len(parts) == 4 and parts[0].startswith("$ lean -o Main.olean Main.lean\n")
            and parts[1] == "$ lean Audit.lean\n" and parts[2].startswith("$ lean Names.lean\n")
            and parts[3] == "$ leanchecker --fresh -v Main\nreplaying Main with --fresh\n\nexit 0",
            "incomplete verification log")
    names = report["axioms"]
    require(study.audited(list(names), parts[2].split("\n", 1)[1]) == names,
            "recorded declarations differ from replay")
    return names


def check_controls(paths, files, names):
    audit = {"tests/Names.lean", "tests/axioms.log"}
    if audit.intersection(paths):
        require(audit.issubset(paths), "incomplete supplemental audit")
        commands = "import Main\n" + "".join(f"#print axioms {n}\n" for n in names)
        require(files["tests/Names.lean"] == commands.encode(), "wrong audit source")
        require(study.audited(list(names), files["tests/axioms.log"].decode()) == names,
                "wrong supplemental audit results")
    for name in set(paths) - audit:
        require(re.fullmatch(r"tests/(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_-]+\.(?:py|md|txt|json)", name),
                "unsupported control path")


def topic_tags(meta):
    tags = meta.get("tags")
    require(isinstance(tags, list) and 1 <= len(tags) <= 32
            and all(type(t) is str and re.fullmatch("[a-z0-9][a-z0-9-]{0,63}", t) for t in tags)
            and len(set(tags)) == len(tags), "invalid topic tags")
    return list(tags)


def project(plan, files, data, pins):
    names = check_log(data)
    meta = rehearsal.record(files["metadata.json"])
    key, title, tags = plan["id"], plan["title"], topic_tags(meta)
    require(re.fullmatch("[A-Za-z0-9_][A-Za-z0-9_-]{0,79}", key)
            and not key.upper().startswith(("OAMD-", "BENCH-")), "private identifiers only")
    check_controls(meta["tests"], files, names)
    terms = files["LICENSE"].decode().strip()
    require(terms and files["AI_DISCLOSURE.md"].decode().strip()
            and files["CITATION.cff"].decode().strip(), "missing provenance")
    payload = dict(files)
    for dest, source in EXTRA.items():
        payload[dest] = data[source]
    body = article(files["paper/index.html"]).decode()
    payload["paper/index.html"] = page(title,
        '<nav><a href="../index.html">Study and downloads</a><a href="main.pdf">PDF</a>'
        '<a href="../lean/Main.lean">Lean</a></nav><p class="notice">' + NOTICE + '</p>' + body,
        "../../../")
    entry = dict(id=key, version=meta["version"], title=title, domain=plan["domain"],
                 summary=plan["summary"], tags=tags, targets=plan["targets"], pins=pins,
                 path=f"research/{key}/",
                 published=False, release_ready=False, human_reviewed=False, peer_reviewed=False,
                 novelty="unresolved", formal="replayed", licence_clearance=False,
                 provenance={p: digest(files[p]) for p in ("LICENSE", "AI_DISCLOSURE.md",
                             "CITATION.cff", "paper/references.bib", "paper/index.html")})
    payload["provenance.json"] = encode(entry)
    payload["SHA256SUMS"] = manifest(payload)
    links = "".join(f'<li><a href="{path}">{label}</a></li>' for label, path in LINKS.items())
    targets = "".join(f"<li><code>{name}</code></li>" for name in plan["targets"])
    body = f"""<section class="hero"><p>{key} · Revision {meta['version']} · {escape(plan['domain'])}</p>
<h1>{escape(title)}</h1><p>{escape(plan['summary'])}</p><p>{' · '.join(tags)}</p></section>
<p class="notice">{NOTICE}</p><section class="grid"><article><h2>Read and reproduce</h2>
<ul>{links}</ul></article><article><h2>Checked declarations</h2><ul>{targets}</ul>
<p><a href="provenance.json">Provenance</a></p><h2>Reuse terms</h2><p>{escape(terms)}</p>
</article></section>"""
    return entry, payload, page(title, body, "../../")


def assemble(db, folder, pins):
    require(type(pins) is list and 1 <= len(pins) <= 16, "expected one or more pinned studies")
    records, pages, entries, seen = {}, {}, [], set()
    for row in pins:
        require(type(row) is dict and set(row) == PINS and all(
            type(v) is str and re.fullmatch("[a-f0-9]{64}", v) for v in row.values()
        ), "invalid catalogue receipt")
        plan, files, data = rehearsal_queue.recover(
            db, folder, row["study_sha256"], row["seal_sha256"], row["evidence"])
        entry, payload, index = project(plan, files, data, row)
        key = entry["id"].casefold()
        require(key not in seen, "conflicting study revisions")
        seen.add(key)
        entries.append(entry)
        base = entry["path"]
        records.update({base + name: value for name, value in payload.items()})
        pages[base + "index.html"] = index
    entries.sort(key=lambda e: e["id"])
    records["catalogue.json"] = encode(entries)
    cards = "".join(f"""<article><p>{escape(e['domain'])} · {e['id']} · v{e['version']}</p>
<h2><a href="{e['path']}index.html">{escape(e['title'])}</a></h2>
<p>{escape(e['summary'])}</p><p>{' · '.join(e['tags'])}</p></article>""" for e in entries)
    pages["index.html"] = page("Private collection", f"""<section class="hero">
<p>Private verification rehearsal</p><h1>Research collection</h1>
<a href="catalogue.json">Machine-readable catalogue</a></section>
<p class="notice">{NOTICE}</p><section class="grid">{cards}</section>""")
    pages["style.css"] = (website.CSS + "math[display=block]{overflow:auto;padding:.5em 0}"
                          "article{min-width:0}main>article{max-width:48rem;margin:auto}").encode()
    pages[".nojekyll"] = b"\n"
    records["SHA256SUMS"] = manifest(records)
    site = {**records, **pages}
    site["SITE-SHA256SUMS"] = manifest(site)
    return entries, records, site


def install(db, folder, pins, root):
    entries, records, site = assemble(db, folder, pins)
    key = digest(site["SITE-SHA256SUMS"])
    tag = "private-collection-" + key
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    require(not root.is_symlink(), "symlink collection root")
    dest = root / key
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        base = Path(tmp)
        for name, branch, content in (("archive", "records", records), ("site", "gh-pages", site)):
            repo = base / name
            old = shadow._install(repo, branch, content, tag)
            require(shadow._install(repo, branch, content, tag) == old, "tag changed on retry")
            _, saved = shadow._read(repo, branch, tag)
            require(saved == content, "tag differs from expected files")
            if name == "archive":
                shared = saved
            else:
                require(all(saved[k] == v for k, v in shared.items()), "changed downloads")
        stage = base / "stage"
        stage.mkdir(mode=0o700)
        for path, value in saved.items():
            target = stage / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(value)
        check_tree(stage, site)
        links = sitecheck.check_site(stage)
        if not os.path.lexists(dest):
            stage.rename(dest)
        check_tree(dest, site)
    return dict(mode="private-offline", preview=str(dest), tag=tag, links=links,
                studies=len(entries), shared=len(records), files=len(site),
                holds=["private source revisions", "no public licence clearance",
                       "production qualification outstanding"],
                published=False, release_ready=False)
