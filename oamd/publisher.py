"""Package and recheck the precise objects being released."""

import json
import os
import re
import shutil
import tempfile
from pathlib import Path

from . import formal_verification as formal
from . import github, manuscript, sitecheck, website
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


def release_gate(dest, item, report, evidence):
    if item["kind"] != "candidate" or not re.fullmatch(r"OAMD-[0-9]{4}-[0-9]{4,}", item["id"]):
        raise ValueError("not a candidate")
    if (
        report["status"] != "verified"
        or report.get("replay") is not True
        or report.get("specification_match") is not True
    ):
        raise ValueError("proof unverified")
    formal.validate(item, (dest / "lean/Main.lean").read_text())
    if formal.digest(dest / "lean/Main.lean") != report["source_sha256"]:
        raise ValueError("source mismatch")
    if formal.audit((dest / "verification/axioms.log").read_text()) != report["axioms"]:
        raise ValueError("inconsistent audit")
    log = (dest / "verification/build.log").read_text()
    if "replaying Main with --fresh" not in log or log.count("exit 0") != 3:
        raise ValueError("missing kernel replay")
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
    if json.loads((dest / "verification/report.json").read_text()) != report:
        raise ValueError("report mismatch")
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


def publish(db, key, data):
    repo = os.environ["OAMD_REPO"]
    item = data["item"]
    with tempfile.TemporaryDirectory() as tmp:
        site = Path(tmp)
        rows = []
        previous = db.execute(
            "SELECT data FROM releases r WHERE key!=? AND revision=(SELECT max(revision) FROM releases WHERE key=r.key) ORDER BY key",
            (key,),
        )
        for record in [json.loads(row[0]) for row in previous] + [data]:
            candidate = record["item"].copy()
            dest = site / "research" / candidate["id"]
            if not re.fullmatch(r"OAMD-[0-9]{4}-[0-9]{4,}", candidate["id"]):
                raise ValueError("bad identifier")
            report = package(dest, candidate)
            release_gate(dest, candidate, report, record["evidence"])
            candidate["published"] = True
            if record.get("notice"):
                candidate["notice"] = record["notice"]
            manuscript.build_package(dest, candidate, report)
            (dest / "verification/review.json").write_text(json.dumps(record["evidence"], indent=2))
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
                bodies.append("theorem " + r["id"].replace("-", "_") + body)
            (site / "Library.lean").write_text(headers[0] + "\n".join(bodies))
        website.render(site, rows, {"Released notes": len(rows)}, preview=False, repo=repo)
        if json.loads((site / "catalogue.json").read_text()) != rows:
            raise ValueError("catalogue failed round trip")
        tag = f"{item['id']}-v{item['revision']}"
        notice = data.get("notice", "")
        return github.publish(
            site,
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
