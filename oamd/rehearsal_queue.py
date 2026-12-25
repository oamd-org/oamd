"""Private, resumable expanded replay of an exact CHECKED study revision.

Only the controller writes. No publisher, identifiers or release transitions.
"""
import json
import re

from . import published, rehearsal, state, study, study_queue
from .receipt import load_verified
from .study import digest, require

BASE = {"plan.json", "study.zip", "Main.lean", "Audit.lean", "report.json",
        "verification.txt", "paper.pdf", "mapping.txt", "review.txt", "prior_work.txt",
        "index.html", "style.css"}
FULL = BASE | {"Expanded.lean", "correspondence.txt", "seal.json", "main.tex",
               "license.txt", "disclosure.txt"}
SUMMARY = """SELECT id,study_sha256,pin,state,attempts,result,message
             FROM rehearsal_queue"""


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS rehearsal_queue(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        study_sha256 TEXT NOT NULL,
        expanded BLOB NOT NULL,
        correspondence BLOB NOT NULL,
        seal BLOB NOT NULL,
        pin TEXT NOT NULL,
        binding TEXT NOT NULL UNIQUE,
        state TEXT NOT NULL DEFAULT 'QUEUED'
            CHECK(state IN ('QUEUED','RUNNING','REHEARSED','FAILED')),
        attempts INTEGER NOT NULL DEFAULT 0 CHECK(attempts >= 0),
        result TEXT,
        message TEXT,
        UNIQUE(study_sha256,pin)
    )""")


def summary(row):
    rid, parent, pin, phase, attempts, result, message = row
    return dict(id=rid, study_sha256=parent, seal_sha256=pin, state=phase,
                attempts=attempts, message=message,
                result=json.loads(result) if phase == "REHEARSED" else None)


def listing(db):
    return [summary(row) for row in db.execute(SUMMARY + " ORDER BY id")]


def _parent(db, folder, parent):
    row = db.execute("""SELECT name,plan,archive,audit,result FROM study_queue
                        WHERE sha256=? AND state='CHECKED'""", (parent,)).fetchone()
    require(row and study_queue.fingerprint(*row[:4]) == parent, "missing or changed revision")
    name, raw, archive, audit, result = row
    record = json.loads(result, object_pairs_hook=study.unique_pairs)
    key = record["evidence"]
    require(type(key) is str and re.fullmatch("[a-f0-9]{64}", key)
            and record.get("published") is False, "invalid parent receipt")
    root = folder / "studies"
    require(not root.is_symlink(), "symlink parent")
    files = load_verified(root / key, key, BASE)
    plan = rehearsal.record(raw)
    report = rehearsal.record(files["report.json"])
    require(plan["id"] == name and files["plan.json"] == raw and files["study.zip"] == archive
            and files["Audit.lean"] == audit and report.get("scope") == "private-replay"
            and report.get("published") is False and report.get("replay") is True
            and report.get("plan_sha256") == digest(raw)
            and report.get("archive_sha256") == digest(archive)
            and report.get("audit_sha256") == digest(audit)
            and report.get("source_sha256") == digest(files["Main.lean"])
            and report.get("log_sha256") == record["log_sha256"] == digest(files["verification.txt"])
            and report.get("lean") == rehearsal.VERSION and report.get("mathlib") == rehearsal.REV
            and set(report["axioms"]) == set(plan["targets"])
            and record["targets"] == len(plan["targets"]), "wrong parent evidence")
    return (raw, archive, audit), key, report


def _prepare(db, folder, parent, expanded, note, seal, pin):
    source, key, report = _parent(db, folder, parent)
    inputs = *source, expanded, note, seal, pin
    plan, _, expected, bindings = rehearsal.prepare(*inputs)
    require(report["source_sha256"] == bindings["source_sha256"]
            and report["axioms"] == {k: expected[k] for k in plan["targets"]},
            "parent history differs")
    binding = state.fingerprint(["private-queue-v1", parent, key, pin])
    return inputs, binding


def submit(db, folder, parent, expanded, note, seal, pin):
    _, binding = _prepare(db, folder, parent, expanded, note, seal, pin)
    db.execute("""INSERT INTO rehearsal_queue(study_sha256,expanded,correspondence,seal,pin,binding)
                  VALUES(?,?,?,?,?,?) ON CONFLICT(study_sha256,pin) DO NOTHING""",
               (parent, expanded, note, seal, pin, binding))
    row = db.execute(SUMMARY + """ WHERE binding=? AND study_sha256=? AND pin=?
                     AND expanded=? AND correspondence=? AND seal=?""",
                     (binding, parent, pin, expanded, note, seal)).fetchone()
    require(row, "stored review or binding changed")
    return summary(row)

def _receipt(root, inputs, result):
    raw, archive, audit, expanded, note, seal, pin = inputs
    key = result["evidence"]
    require(type(key) is str and re.fullmatch("[a-f0-9]{64}", key)
            and result["published"] is False and result["release_ready"] is False
            and result["seal_sha256"] == pin, "invalid rehearsal result")
    files = load_verified(root / key, key, FULL)
    report = rehearsal.record(files["report.json"])
    require((files["plan.json"], files["study.zip"], files["Audit.lean"],
             files["Expanded.lean"], files["correspondence.txt"], files["seal.json"]) ==
            (raw, archive, audit, expanded, note, seal), "wrong rehearsal input")
    pair = result["delivery"]
    require(set(pair) == {"mode", "tag", "shared_files", "records_manifest", "archive_reused",
                          "site_reused", "published", "release_ready"}
            and all(type(n) is int for n in (result["targets"], result["declarations"],
                                              pair["shared_files"])), "invalid delivery receipt")
    records = {k: v for k, v in files.items() if k not in ("index.html", "style.css")}
    approved = rehearsal.record(seal)
    require(report["scope"] == "private-rehearsal" and report["replay"] is True
            and report["release_ready"] is False and report["published"] is False
            and report["seal_sha256"] == pin
            and report["targets"] == approved["targets"]
            and list(report["axioms"]) == approved["declarations"]
            and result["targets"] == len(approved["targets"])
            and result["declarations"] == len(approved["declarations"])
            and report["log_sha256"] == result["log_sha256"] == digest(files["verification.txt"])
            and pair["mode"] == "offline-git" and pair["tag"] == "private-study-" + key
            and pair["archive_reused"] is True and pair["site_reused"] is True
            and pair["published"] is False and pair["release_ready"] is False
            and pair["records_manifest"] == digest(study.manifest(records))
            and pair["shared_files"] == len(records), "incomplete rehearsal")
    return {k: result[k] for k in ("evidence", "delivery", "targets", "declarations",
                                   "log_sha256", "published", "release_ready")}


def recover(db, folder, parent, pin, evidence):
    """Recover reviewed source and evidence from independent pins under the writer lock."""
    row = db.execute("""SELECT expanded,correspondence,seal,binding,result
        FROM rehearsal_queue WHERE study_sha256=? AND pin=? AND state='REHEARSED'""",
                     (parent, pin)).fetchone()
    require(row, "no matching completed rehearsal")
    expanded, note, seal, binding, encoded = row
    inputs, actual = _prepare(db, folder, parent, expanded, note, seal, pin)
    result = json.loads(encoded, object_pairs_hook=study.unique_pairs)
    root = folder / "rehearsals"
    require(not root.is_symlink() and actual == binding and result["evidence"] == evidence,
            "changed rehearsal binding")
    saved = _receipt(root, inputs, dict(result, seal_sha256=pin))
    require(result == saved, "unexpected receipt fields")
    plan, files, expected, bindings = rehearsal.prepare(*inputs)
    data = load_verified(root / evidence, evidence, FULL)
    log = data["verification.txt"]
    rebuilt = rehearsal.render(*inputs, plan, files, expected, bindings, log)
    require(digest(rebuilt.pop("SHA256SUMS")) == evidence and rebuilt == data,
            "stored preview differs from reviewed input")
    return plan, files, data


def run_one(db, folder):
    expired = db.execute("""UPDATE rehearsal_queue SET state='FAILED',message='interrupted_twice'
        WHERE state='RUNNING' AND attempts>=? RETURNING id""", (study_queue.MAX_ATTEMPTS,)).fetchall()
    row = db.execute("""SELECT id,study_sha256,expanded,correspondence,seal,pin,binding
        FROM rehearsal_queue WHERE state IN ('RUNNING','QUEUED')
        ORDER BY state='RUNNING' DESC,message IS NOT NULL,id LIMIT 1""").fetchone()
    if row is None:
        if expired:
            return summary(db.execute(SUMMARY + " WHERE id=?", expired[0]).fetchone())
        return {"state": "IDLE"}
    rid = row[0]
    db.execute("UPDATE rehearsal_queue SET state='RUNNING',attempts=attempts+1 WHERE id=?", (rid,))
    message = "integrity_failure"
    try:
        inputs, binding = _prepare(db, folder, *row[1:-1])
        require(binding == row[-1], "rehearsal evidence changed")
        message = "rehearsal_failed"
        root = folder / "rehearsals"
        result = rehearsal.rehearse(*inputs, root)
        encoded = json.dumps(_receipt(root, inputs, result))
    except Exception as error:
        if message == "rehearsal_failed" and published.could_not_run(error):
            db.execute("""UPDATE rehearsal_queue SET state='QUEUED',attempts=attempts-1,
                          message='not_checked' WHERE id=?""", (rid,))
            raise
        # Preserve RUNNING on process interruption and exclude untrusted diagnostic text.
        db.execute("UPDATE rehearsal_queue SET state='FAILED',message=? WHERE id=?", (message, rid))
    else:
        db.execute("UPDATE rehearsal_queue SET state='REHEARSED',result=?,message=NULL WHERE id=?", (encoded, rid))
    return summary(db.execute(SUMMARY + " WHERE id=?", (rid,)).fetchone())
