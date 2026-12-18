"""One validated payload for the archive and its static web mirror."""

import hashlib
import json
import re

from . import github, sitecheck

PACKAGE = frozenset(
    """AI_DISCLOSURE.md CITATION.cff LICENSE README.md derivations/README.md lean/Audit.lean
    lean/Main.lean lean/README.md lean/lake-manifest.json lean/lakefile.toml lean/lean-toolchain
    metadata.json novelty_assessment.md paper/main.html paper/main.pdf paper/main.tex
    paper/references.bib tests/README.md theorem_mapping.md verification/axioms.log
    verification/build.log verification/report.json""".split()
)
PAGES = frozenset(
    """.nojekyll about.html domains.html index.html library.html methodology.html
    research.html rss.xml sitemap.xml statistics.html style.css""".split()
)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def split(site, rows, tag, *, shadow):
    """Use only the reviewed package layout, rejecting extra and missing paths."""
    sitecheck.check_site(site)
    pages = github._site_files(site)
    if not rows or json.loads(pages["catalogue.json"]) != rows:
        raise ValueError("catalogue mismatch")
    shared = {"catalogue.json"}
    html = set(PAGES)
    identifiers = set()
    tags = set()
    for item in rows:
        ident = item["id"]
        revision = item["revision"]
        pattern = r"BENCH-0[1-5]" if shadow else r"OAMD-[0-9]{4}-[0-9]{4,}"
        if (
            not re.fullmatch(pattern, ident)
            or ident in identifiers
            or type(revision) is not int
            or revision < 1
            or item["kind"] != ("reproduction" if shadow else "candidate")
            or item.get("published", False) is not (not shadow)
            or item["status"] != "verified"
        ):
            raise ValueError("ineligible record or revision")
        identifiers.add(ident)
        tags.add(f"{ident}-v{revision}")
        base = f"research/{ident}/"
        html.add(base + "index.html")
        shared.update(base + path for path in PACKAGE)
        if not shadow:
            shared.add(base + "verification/review.json")
        report = json.loads(pages[base + "verification/report.json"])
        meta = json.loads(pages[base + "metadata.json"])
        if (
            meta
            != dict(
                item=item, verification=report, release_status="draft" if shadow else "published"
            )
            or report["status"] != "verified"
            or report.get("replay") is not True
            or report.get("specification_match") is not True
            or digest(pages[base + "lean/Main.lean"]) != report["source_sha256"]
        ):
            raise ValueError("package evidence mismatch")
    if not shadow and tag not in tags:
        raise ValueError("unmatched research version")
    if not shadow and any(not r.get("notice", "").startswith("RETRACTED") for r in rows):
        shared.add("Library.lean")
    if set(pages) != html | shared or any(not pages[k] for k in shared):
        raise ValueError("unexpected or incomplete snapshot files")
    records = {name: pages[name] for name in sorted(shared)}
    inventory = dict(
        format="oamd-pair-v1",
        tag=tag,
        shadow=shadow,
        sha256={k: digest(v) for k, v in records.items()},
        web_sha256={k: digest(pages[k]) for k in sorted(html)},
    )
    pages["snapshot.json"] = records["snapshot.json"] = (
        json.dumps(inventory, sort_keys=True, indent=2) + "\n"
    ).encode()
    records[".nojekyll"] = b""
    title = "Private rehearsal · reproduced results only" if shadow else "OAMD research records"
    records["README.md"] = (
        f"# {title}\n\nSnapshot {tag}. See catalogue.json and snapshot.json.\n"
    ).encode()
    return records, pages


def compare(records, pages, tag, *, shadow):
    """Check a retrieved pair against its manifest, including the archive file set."""
    if records["snapshot.json"] != pages["snapshot.json"]:
        raise ValueError("snapshot manifests differ")
    manifest = json.loads(records["snapshot.json"])
    if (
        manifest.get("format") != "oamd-pair-v1"
        or manifest.get("tag") != tag
        or manifest.get("shadow") is not shadow
    ):
        raise ValueError("snapshot mode or tag mismatch")
    files = manifest["sha256"]
    if "catalogue.json" not in files or set(files) | {
        ".nojekyll",
        "README.md",
        "snapshot.json",
    } != set(records):
        raise ValueError("archive contents differ")
    web = manifest["web_sha256"]
    if set(pages) != set(web) | set(files) | {"snapshot.json"}:
        raise ValueError("site contains unexpected or missing files")
    if any(digest(pages[name]) != expected for name, expected in web.items()):
        raise ValueError("site page differs from snapshot")
    if any(not github._valid_path(name) for name in set(records) | set(pages)):
        raise ValueError("unmanaged files")
    for name, expected in files.items():
        if pages.get(name) != records[name] or digest(records[name]) != expected:
            raise ValueError("snapshot payload mismatch")
    return len(files)
