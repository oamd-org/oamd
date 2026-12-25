"""Single-writer state machine. Only the configured release step can publish."""

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from . import discovery, literature, publisher, reasoning, review, shadow, state
from .discovery import ROOT


def build_id():
    files = [
        *ROOT.glob("lean/lake-manifest.json"),
        *ROOT.glob("oamd/*.py"),
        *ROOT.glob("tests/*.py"),
        ROOT / "lean/lean-toolchain",
        ROOT / "lean/lakefile.toml",
        ROOT / "uv.lock",
        ROOT / "configuration/domains.toml",
    ]
    return state.fingerprint([p.read_text() for p in sorted(files)])


def benchmark(folder, say=lambda line: None):
    items = []
    for i in range(5):
        item = discovery.reproduction(i)
        say(f"Example {i + 1} of 5: {item['title']}")
        publisher.package(folder / "research" / item["id"], item)
        items.append(item)
    result = dict(
        reproductions=len(items),
        verified=sum(i["status"] == "verified" for i in items),
        blocked=sum(i["status"] == "blocked" for i in items),
        failed=sum(i["status"] == "failed" for i in items),
    )
    publisher.preview(folder, items, result)
    solution, rejections = discovery.path_demo()
    (folder / "search.json").write_text(
        json.dumps(dict(kind="reproduction", solution=solution, disproved=rejections), indent=2)
    )
    return result


def qualify(db, folder=None):
    baseline = build_id()
    db.execute("DELETE FROM settings WHERE key='qualified'")
    subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-q"],
        cwd=ROOT,
        check=True,
        env={"PATH": "/usr/bin:/bin", "HOME": str(Path.home())},
        timeout=120,
    )
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) if folder is None else folder / "qualification" / str(time.time_ns())
        result = benchmark(root)
        if result["verified"] != 5:
            raise RuntimeError("qualification blocked: " + json.dumps(result))
        result["shadow"] = shadow.rehearse(root)
        result["negative_controls"] = publisher.formal.negative_checks()
        result["search"] = path_investigation(root / "path")
        if baseline != build_id():
            raise RuntimeError("build changed during qualification")
        result.update(build=baseline)
        if folder is not None:
            result["evidence"] = str(root)
            (root / "result.json").write_text(json.dumps(result, indent=2))
    db.execute("INSERT INTO settings VALUES('qualified',?)", (baseline,))
    return result


def path_investigation(root):
    """Exercise a real bounded conjecture search without entering the release queue."""
    solution, failures = discovery.path_demo()
    if [k for k, _ in failures] != [4, 3, 2]:
        raise RuntimeError("unexpected search evidence")
    item = dict(
        solution,
        id="PATH-01",
        kind="reproduction",
        spec=discovery.PATH_SPEC,
        title="A sharp two-edge path estimate",
        domain="Graph theory and combinatorics",
        motivation="Bound the squared endpoint difference using the energy of a two-edge path, weighted by a common squared factor.",
        limitations="This is the elementary two-term Cauchy inequality. Lean checks both the bound and failure for every larger multiplier.",
        novelty="Known inequality. The search is a reproducibility exercise.",
        reference="D. A. Spielman, Graphs, Vectors, and Matrices (background)",
        url="http://cs-www.cs.yale.edu/homes/spielman/PAPERS/bull1557.pdf",
        revision=1,
        date=discovery.today(),
        model="Codex, SymPy and Lean templates",
    )
    dest = root / "research" / item["id"]
    report = publisher.package(dest, item)
    evidence = dict(rejected=failures, accepted=1, status=report["status"])
    (dest / "search.json").write_text(json.dumps(evidence, indent=2))
    if report["status"] != "verified":
        raise RuntimeError("SOS proof qualification failed. See " + str(dest))
    publisher.preview(root, [item], {"Rejected multipliers": len(failures)})
    return evidence


def qualified(db):
    return bool(
        db.execute(
            "SELECT 1 FROM settings WHERE key='qualified' AND value=?", (build_id(),)
        ).fetchone()
    )


def mine(db, config):
    row = db.execute("SELECT value FROM settings WHERE key='cursor'").fetchone()
    i = int(row[0]) if row else 0
    lap, index = divmod(i, len(discovery.DOMAINS))
    domain = discovery.DOMAINS[index]
    queries = [domain["query"], *domain.get("alternatives", [])]
    query = queries[lap % len(queries)]
    records = literature.search(query, sources=config["sources"], limit=10)
    leads = literature.opportunities(records)
    prior = db.execute("SELECT count(*) FROM articles").fetchone()[0]
    jobs = db.execute("SELECT count(*) FROM jobs").fetchone()[0]
    state.ingest(db, domain["name"], records, leads)
    result = dict(
        domain=domain["name"],
        query=query,
        retrieved=len(records),
        leads=len(leads),
        new_records=db.execute("SELECT count(*) FROM articles").fetchone()[0] - prior,
        new_jobs=db.execute("SELECT count(*) FROM jobs").fetchone()[0] - jobs,
    )
    # Only advance after ingestion. Retrying an interrupted ingest is idempotent.
    db.execute("BEGIN IMMEDIATE")
    try:
        db.execute("INSERT OR REPLACE INTO settings VALUES('cursor',?)", (str(i + 1),))
        db.execute(
            "INSERT INTO events VALUES(?,?,?,?)",
            ("search-" + str(i), "SEARCH", json.dumps(result), int(time.time())),
        )
        db.execute("COMMIT")
    except BaseException:
        db.execute("ROLLBACK")
        raise
    return result


def advance(db, key, stage, d, config, folder):
    if stage == "DISCOVERED":
        d["screen"] = review.screen(db, key, d)
        return "SCREENED"
    if stage == "SCREENED":
        return "SELECTED" if d["screen"].get("viable") is True else "ARCHIVED"
    if stage == "SELECTED":
        return "INVESTIGATING"
    if stage == "INVESTIGATING":
        d["proposal"] = review.derive(db, key, d)
        return "CONJECTURED" if d["proposal"] else "ARCHIVED"
    if stage == "CONJECTURED":
        reasoning.stats(db)
        try:
            item = review.candidate(db, key, d, state.ident(db, key, discovery.today()[:4]))
        except discovery.Disproved as exc:
            d["counterexample"] = str(exc)
            return "DISPROVED"
        except (KeyError, ValueError) as exc:
            if d.get("repairs", 0) >= config["max_repairs"]:
                return "ARCHIVED"
            d["repairs"] = d.get("repairs", 0) + 1
            d["repair"] = dict(error=str(exc), attempt=d["proposal"])
            return "INVESTIGATING"
        if db.execute(
            "SELECT 1 FROM library WHERE statement=?", (item["lean_statement"],)
        ).fetchone():
            return "ARCHIVED"
        d["review"] = review.adversary(db, key, item)
        if any(d["review"].get(k) is not True for k in ("sound", "useful", "correspondence")):
            return "ARCHIVED"
        item["model"] = (
            ", ".join(
                r[0]
                for r in db.execute(
                    "SELECT DISTINCT model FROM reasoning_usage WHERE job=? ORDER BY model", (key,)
                )
            )
            + " with SymPy and generated Lean templates"
        )
        d["math_receipt"] = review.math_receipt(db, key, item, d["review"])
        d["item"] = item
        return "PROOF_FOUND"
    if stage == "PROOF_FOUND":
        return "FORMALISING"
    item = d["item"]
    dest = folder / "research" / item["id"]
    if stage in {"FORMALISING", "VERIFIED"}:
        if d.get("math_receipt") != review.math_receipt(db, key, item, d["review"]):
            raise ValueError("independent mathematical review changed")
    if stage == "FORMALISING":
        d["report"] = publisher.package(dest, item)
        if d["report"]["status"] != "verified":
            return "VERIFICATION_FAILED"
        return "VERIFIED"
    if stage == "VERIFIED":
        publisher.proof_gate(dest, item, d["report"])
        db.execute(
            "INSERT OR IGNORE INTO library VALUES(?,?,?)",
            (item["lean_statement"], key, item["tactic"]),
        )
        query = review.prose(d["proposal"]["query"], 140)
        if "prior_art" not in d:
            d["prior_art"] = literature.search(query, sources=config["sources"], limit=6)
            # The mailbox hashes its evidence. Re-querying on resume could orphan
            # a completed review or substitute a different body of literature.
            state.checkpoint(db, key, stage, d, "prior work snapshot")
        records = d["prior_art"]
        assessment = review.assessment(query, records)
        if not assessment:
            return "ARCHIVED"
        verdict = review.novelty(db, key, item, query, records)
        if verdict.get("distinct") is not True or verdict.get("sufficient") is not True:
            return "ARCHIVED"
        item["novelty"] = review.assessment_text(verdict)
        item["model"] = (
            ", ".join(
                r[0]
                for r in db.execute(
                    "SELECT DISTINCT model FROM reasoning_usage WHERE job=? ORDER BY model", (key,)
                )
            )
            + " with SymPy and generated Lean templates"
        )
        d["evidence"] = dict(
            review=d["review"],
            math_receipt=d["math_receipt"],
            novelty=verdict,
            query=query,
            related=assessment["related"][:10],
            sources=assessment["sources"],
            binding=state.fingerprint(item),
        )
        d["evidence"]["prior_receipt"] = review.prior_receipt(db, key, item, records, d["evidence"])
        publisher.manuscript.build_package(dest, item, d["report"])
        (dest / "verification/review.json").write_text(json.dumps(d["evidence"], indent=2))
        return "NOVELTY_ASSESSED"
    if stage == "NOVELTY_ASSESSED":
        publisher.release_gate(
            dest, item, d["report"], d["evidence"], db=db, key=key, records=d["prior_art"]
        )
        return "RELEASE_READY"
    if stage == "RELEASE_READY" and config["publish"] is True and qualified(db):
        state.reserve_delivery(db, key)
        d["release"] = publisher.publish(db, key, d)
        return d.get("action", "PUBLISHED")
    raise RuntimeError("release disabled or unqualified")


def cycle(db, config, folder, say=lambda line: None):
    if config["mode"] == "benchmark":
        return benchmark(folder / "benchmark", say)
    if config["mode"] != "research" or not qualified(db):
        raise RuntimeError("research requires qualification")
    if not 1 <= config["max_failures"] <= 5 or not 0 <= config["max_repairs"] <= 3:
        raise ValueError("unsafe retry limits")
    if config["publish"] is True and not all(
        os.getenv(k)
        for k in ("OAMD_REPO", "OAMD_GITHUB_TOKEN", "OAMD_SITE_REPO", "OAMD_SITE_TOKEN")
    ):
        raise RuntimeError("release credentials unavailable")
    active = [
        (k, s, json.loads(d), n)
        for k, s, d, n in db.execute("SELECT key,state,data,failed FROM jobs ORDER BY updated,key")
        if s not in state.TERMINAL and (s != "RELEASE_READY" or config["publish"] is True)
    ]
    if not active:
        return mine(db, config)
    # A pending request belongs to exactly one investigation. Other work
    # can proceed while an independent reviewer is unavailable.
    waiting = {r["job"] for r in reasoning.pending(db)}
    owner = state.pending_delivery(db)
    ready = [
        row
        for row in active
        if row[0] not in waiting
        and (
            row[1] != "RELEASE_READY"
            or (owner in (None, row[0]) and row[3] < config["max_failures"])
        )
    ]
    if not ready:
        if owner and config["publish"]:
            return dict(delivery_waiting=owner)
        return dict(waiting=len(active))
    key, stage, data, failed = max(
        ready, key=lambda r: (-r[3], r[1] != "DISCOVERED", r[2]["lead"]["score"])
    )
    for _ in range(20):
        try:
            next_stage = advance(db, key, stage, data, config, folder)
        except reasoning.BudgetError:
            raise
        except Exception as exc:
            failed += 1
            if failed >= config["max_failures"] and stage != "RELEASE_READY":
                stage = "ARCHIVED"
            state.checkpoint(db, key, stage, data, type(exc).__name__, failed)
            raise
        stage = next_stage
        state.checkpoint(db, key, stage, data)
        failed = 0
        if stage in state.TERMINAL or (
            stage == "RELEASE_READY" and (not config["publish"] or owner not in (None, key))
        ):
            break
    return dict(job=key, state=stage)
