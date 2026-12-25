"""Private study replays. Writers hold worker.lock through the whole operation.

Use the controller's autocommit connection. A crash can repeat a replay after
the evidence directory is written. Its immutable content makes this safe.
"""

import hashlib
import json
import sqlite3
from pathlib import Path

from . import published, study

MAX_ATTEMPTS = 2
SUMMARY = """SELECT id,name,state,attempts,sha256,length(plan),length(archive),
             length(audit),result,message FROM study_queue"""


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS study_queue (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        plan BLOB NOT NULL,
        archive BLOB NOT NULL,
        audit BLOB NOT NULL,
        sha256 TEXT NOT NULL UNIQUE,
        state TEXT NOT NULL DEFAULT 'QUEUED'
            CHECK(state IN ('QUEUED','RUNNING','CHECKED','FAILED')),
        attempts INTEGER NOT NULL DEFAULT 0 CHECK(attempts >= 0),
        result TEXT,
        message TEXT
    )""")


def fingerprint(name, plan, archive, audit):
    h = hashlib.sha256(b"study_queue/v1\0")
    for blob in (name.encode(), plan, archive, audit):
        h.update(len(blob).to_bytes(8, "big"))
        h.update(blob)
    return h.hexdigest()


def _summary(row):
    rid, name, state, attempts, digest, p, a, u, result, message = row
    return dict(id=rid, name=name, state=state, attempts=attempts, sha256=digest,
                plan_bytes=p, archive_bytes=a, audit_bytes=u, message=message,
                result=json.loads(result) if state == "CHECKED" else None)


def listing(db):
    return [_summary(row) for row in db.execute(SUMMARY + " ORDER BY id")]


def snapshot(path, *, rehearsals=False):
    """List committed states while another process is replaying a study."""
    try:
        path.stat()
    except FileNotFoundError:
        return []
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, isolation_level=None)
    try:
        db.execute("BEGIN")
        if rehearsals:
            from . import rehearsal_queue
            if not db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='rehearsal_queue'"
            ).fetchone():
                return []
            return rehearsal_queue.listing(db)
        if not db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='study_queue'"
        ).fetchone():
            return []
        return listing(db)
    finally:
        db.close()


def submit(db, plan, archive, audit):
    spec, _ = study.validate(plan, archive, audit)
    name = spec["id"]
    digest = fingerprint(name, plan, archive, audit)
    db.execute("""INSERT INTO study_queue(name,plan,archive,audit,sha256)
                  VALUES(?,?,?,?,?) ON CONFLICT(sha256) DO NOTHING""",
               (name, plan, archive, audit, digest))
    return _summary(db.execute(SUMMARY + " WHERE sha256=?", (digest,)).fetchone())


def run_one(db, root):
    expired = db.execute("""UPDATE study_queue SET state='FAILED', message='interrupted_twice'
                  WHERE state='RUNNING' AND attempts>=? RETURNING id""", (MAX_ATTEMPTS,)).fetchall()
    row = db.execute("""SELECT id,name,plan,archive,audit,sha256 FROM study_queue
                        WHERE state IN ('RUNNING','QUEUED')
                        ORDER BY state='RUNNING' DESC,message IS NOT NULL,id
                        LIMIT 1""").fetchone()
    if row is None:
        if expired:
            return _summary(db.execute(SUMMARY + " WHERE id=?", expired[0]).fetchone())
        return dict(state="IDLE")
    rid, name, plan, archive, audit, digest = row
    db.execute("UPDATE study_queue SET state='RUNNING', attempts=attempts+1 WHERE id=?", (rid,))
    message = "integrity_failure"
    try:
        if fingerprint(name, plan, archive, audit) != digest:
            raise ValueError("stored inputs changed")
        message = "replay_failed"
        result = study.study_bytes(plan, archive, audit, root)
        study.require(result["replay"] is True and result["published"] is False,
                      "incomplete private replay")
        evidence = Path(result["preview"]).name
        encoded = json.dumps(dict(evidence=evidence, targets=result["targets"],
                                  log_sha256=result["log_sha256"], published=False))
    except Exception as error:
        if published.could_not_run(error):
            # No verdict, so it waits for another try, behind studies not yet tried.
            db.execute("""UPDATE study_queue SET state='QUEUED',attempts=attempts-1,
                          message='not_checked' WHERE id=?""", (rid,))
            raise
        # An interrupt leaves RUNNING for the next lock holder. Never store untrusted logs.
        db.execute("UPDATE study_queue SET state='FAILED',message=? WHERE id=?", (message, rid))
    else:
        db.execute("UPDATE study_queue SET state='CHECKED',result=?,message=NULL WHERE id=?", (encoded, rid))
    return _summary(db.execute(SUMMARY + " WHERE id=?", (rid,)).fetchone())
