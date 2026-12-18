"""Package and recheck the precise objects being released."""

import json
import os
import re
import shutil
import tempfile
from pathlib import Path

from . import formal_verification as formal
from . import github, manuscript, review, sitecheck, snapshots, website
from .state import fingerprint


def decorate(item, report):
    item.update(
        status=report["status"],
        formal_status=report["status"],
        human_review_status="No human review",
        peer_review_status="No peer review",
        novelty_status="Existing result"
        if item["kind"] == "reproduction"
        else "Automated assessment only",
        math_tex=item["lean_statement"]
        .split(", ", 1)[1]
        .replace("≤", r"\leq ")
        .replace("*", r"\,"),
    )
    return item


def package(folder, item):
    report = formal.verify(folder, item)
    manuscript.build_package(folder, decorate(item, report), report)
    return report


def proof_gate(dest, item, report):
    """Check the same proof before reuse, release preparation and publication."""
    if (
        report["status"] != "verified"
        or report.get("replay") is not True
        or report.get("specification_match") is not True
        or report.get("lean") != formal.VERSION
        or report.get("mathlib") != formal.REV
    ):
        raise ValueError("proof unverified")
    formal.validate(item, (dest / "lean/Main.lean").read_text())
    if formal.digest(dest / "lean/Main.lean") != report["source_sha256"]:
        raise ValueError("source mismatch")
    if (dest / "lean/Audit.lean").read_text() != formal.audit_source(item):
        raise ValueError("changed type audit")
    for name in ("lakefile.toml", "lean-toolchain", "lake-manifest.json"):
        if formal.digest(dest / "lean" / name) != formal.digest(formal.LEAN / name):
            raise ValueError("changed pinned dependency file")
    audits = formal.named_audits(
        (dest / "verification/axioms.log").read_text(), bool(item.get("optimal_lean"))
    )
    if (
        audits != report.get("named_axioms")
        or sorted(set().union(*audits.values())) != report["axioms"]
    ):
        raise ValueError("inconsistent audit")
    log = (dest / "verification/build.log").read_text()
    if "replaying Main with --fresh" not in log or log.count("exit 0") != 3:
        raise ValueError("missing kernel replay")
    if json.loads((dest / "verification/report.json").read_text()) != report:
        raise ValueError("report mismatch")


def release_gate(dest, item, report, evidence, *, db, key, records):
    if item["kind"] != "candidate" or not re.fullmatch(r"OAMD-[0-9]{4}-[0-9]{4,}", item["id"]):
        raise ValueError("not a candidate")
    proof_gate(dest, item, report)
    for name in [
        "paper/main.pdf",
        "paper/main.tex",
        "paper/main.html",
        "paper/references.bib",
        "metadata.json",
        "verification/report.json",
        "lean/lake-manifest.json",
        "lean/Audit.lean",
        "lean/lean-toolchain",
        "lean/lakefile.toml",
        "lean/README.md",
        "LICENSE",
        "CITATION.cff",
        "theorem_mapping.md",
        "novelty_assessment.md",
        "AI_DISCLOSURE.md",
        "derivations/README.md",
    ]:
        if not (dest / name).is_file() or not (dest / name).stat().st_size:
            raise ValueError("incomplete package")
    metadata = json.loads((dest / "metadata.json").read_text())
    if metadata != dict(item=item, verification=report, release_status="draft"):
        raise ValueError("metadata mismatch")
    # A file being present gives no assurance about which theorem it describes.
    with tempfile.TemporaryDirectory() as tmp:
        clean = Path(tmp)
        manuscript.build_package(clean, item, report)
        for path in clean.rglob("*"):
            if path.is_file() and formal.digest(path) != formal.digest(
                dest / path.relative_to(clean)
            ):
                raise ValueError("manuscript package differs from the reviewed inputs")
    if len(evidence["review"].get("rationale", "").strip()) < 10:
        raise ValueError("missing adversarial review")
    if any(evidence["review"].get(k) is not True for k in ("correspondence", "sound", "useful")):
        raise ValueError("adversarial review failed")
    if any(evidence["novelty"].get(k) is not True for k in ("distinct", "sufficient")):
        raise ValueError("novelty unresolved")
    if (
        len(set(evidence["sources"])) < 2
        or not evidence["related"]
        or evidence["binding"] != fingerprint(item)
    ):
        raise ValueError("unbound or incomplete prior work evidence")
    if evidence.get("math_receipt") != review.math_receipt(db, key, item, evidence["review"]):
        raise ValueError("independent mathematical review changed")
    if evidence.get("prior_receipt") != review.prior_receipt(db, key, item, records, evidence):
        raise ValueError("prior review changed")
    if evidence["math_receipt"]["request_sha256"] == evidence["prior_receipt"]["request_sha256"]:
        raise ValueError("distinct reviews required")
    if json.loads((dest / "verification/review.json").read_text()) != evidence:
        raise ValueError("review package mismatch")


def publish(db, key, data):
    repo = os.environ["OAMD_REPO"]
    item = data["item"]
    with tempfile.TemporaryDirectory() as tmp:
        site = Path(tmp)
        rows = []
        previous = db.execute(
            "SELECT key,data FROM releases r WHERE key!=? AND revision=(SELECT max(revision) FROM releases WHERE key=r.key) ORDER BY key",
            (key,),
        )
        for record_key, record in [(k, json.loads(payload)) for k, payload in previous] + [
            (key, data)
        ]:
            candidate = record["item"].copy()
            dest = site / "research" / candidate["id"]
            if not re.fullmatch(r"OAMD-[0-9]{4}-[0-9]{4,}", candidate["id"]):
                raise ValueError("bad identifier")
            report = package(dest, candidate)
            (dest / "verification/review.json").write_text(json.dumps(record["evidence"], indent=2))
            release_gate(
                dest,
                candidate,
                report,
                record["evidence"],
                db=db,
                key=record_key,
                records=record["prior_art"],
            )
            candidate["published"] = True
            if record.get("notice"):
                candidate["notice"] = record["notice"]
            manuscript.build_package(dest, candidate, report)
            refs = ["", "## Records considered by the automated comparison", ""]
            for record_ref in record["evidence"]["related"]:
                # Do not reproduce abstracts or insert provider markup into Markdown.
                url = record_ref["url"].replace("http://arxiv.org/", "https://arxiv.org/")
                if re.fullmatch(
                    r"https://(?:arxiv\.org|doi\.org|openalex\.org)/[A-Za-z0-9._()/:-]+", url
                ):
                    refs.append("- <" + url + ">")
            if len(refs) == 3:
                raise ValueError("no valid prior work URLs")
            with (dest / "novelty_assessment.md").open("a") as handle:
                handle.write("\n".join(refs) + "\n")
            rows.append(candidate)
        rows.sort(key=lambda r: r["id"], reverse=True)
        # The combined source is a convenience export. The proof record covers each module separately.
        active = [r for r in rows if not r.get("notice", "").startswith("RETRACTED")]
        if active:
            headers = []
            bodies = []
            for r in active:
                code = (site / "research" / r["id"] / "lean/Main.lean").read_text()
                head, body = code.split("theorem oamd_main", 1)
                headers.append(head)
                identifier = r["id"].replace("-", "_")
                bodies.append(
                    "theorem "
                    + identifier
                    + body.replace("theorem oamd_optimal", "theorem " + identifier + "_optimal")
                )
            (site / "Library.lean").write_text(headers[0] + "\n".join(bodies))
        website.render(site, rows, {"Released notes": len(rows)}, preview=False, repo=repo)
        sitecheck.check_site(site)
        if json.loads((site / "catalogue.json").read_text()) != rows:
            raise ValueError("catalogue failed round trip")
        tag = f"{item['id']}-v{item['revision']}"
        notice = data.get("notice", "")
        records, pages = snapshots.split(site, rows, tag, shadow=False)
        return github.publish_pair(
            records,
            pages,
            repo,
            tag,
            item["title"],
            f"{notice} AI-generated. No human review or peer review. Only the formal proposition was kernel-checked. Novelty is uncertain.",
        )


def preview(folder, items, stats):
    site = folder / "site"
    website.render(site, items, stats)
    for item in items:
        name = item["id"]
        shutil.copytree(folder / "research" / name, site / "research" / name, dirs_exist_ok=True)
    sitecheck.check_site(site)
