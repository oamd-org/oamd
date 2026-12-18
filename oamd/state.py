"""One writer, crash-safe checkpoints, deduplicated jobs and a local usage ledger."""

import hashlib
import json
import sqlite3
import time

from . import reasoning

STATES = """DISCOVERED SCREENED SELECTED INVESTIGATING CONJECTURED DISPROVED
PROOF_FOUND FORMALISING VERIFICATION_FAILED VERIFIED NOVELTY_ASSESSED
RELEASE_READY PUBLISHED CORRECTED RETRACTED ARCHIVED""".split()
TERMINAL = {"DISPROVED", "RETRACTED", "ARCHIVED", "PUBLISHED", "CORRECTED", "VERIFICATION_FAILED"}


def fingerprint(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def connect(path):
    db = sqlite3.connect(path, isolation_level=None, timeout=10)
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA synchronous=FULL")
    db.executescript("""
    CREATE TABLE IF NOT EXISTS jobs(
      key TEXT PRIMARY KEY,state TEXT NOT NULL,data TEXT NOT NULL,failed INTEGER DEFAULT 0,
      updated INTEGER NOT NULL,created INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS events(key TEXT,state TEXT,detail TEXT,at INTEGER);
    CREATE TABLE IF NOT EXISTS articles(key TEXT PRIMARY KEY, data TEXT);
    CREATE TABLE IF NOT EXISTS library(statement TEXT PRIMARY KEY,job TEXT,source TEXT);
    CREATE TABLE IF NOT EXISTS releases(key TEXT,revision INTEGER,data TEXT,PRIMARY KEY(key,revision));
    CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT);
    CREATE TABLE IF NOT EXISTS identifiers(n INTEGER PRIMARY KEY AUTOINCREMENT,job TEXT UNIQUE,year TEXT);
    """)
    return db


def ident(db, key, year):
    db.execute("INSERT OR IGNORE INTO identifiers(job,year) VALUES(?,?)", (key, year))
    n, y = db.execute("SELECT n,year FROM identifiers WHERE job=?", (key,)).fetchone()
    return f"OAMD-{y}-{n:04}"


def checkpoint(db, key, state, data, detail="", failures=0):
    if state not in STATES:
        raise ValueError("unknown state")
    now = int(time.time())
    db.execute("BEGIN IMMEDIATE")
    try:
        db.execute(
            """INSERT INTO jobs VALUES(?,?,?,?,?,?)
        ON CONFLICT(key) DO UPDATE SET state=excluded.state,data=excluded.data,
        failed=excluded.failed,updated=excluded.updated""",
            (key, state, json.dumps(data), failures, now, now),
        )
        db.execute("INSERT INTO events VALUES(?,?,?,?)", (key, state, detail, now))
        if state in ("PUBLISHED", "CORRECTED", "RETRACTED"):
            db.execute(
                "INSERT OR IGNORE INTO releases VALUES(?,?,?)",
                (key, data["item"]["revision"], json.dumps(data)),
            )
            if state == "RETRACTED":
                db.execute("DELETE FROM library WHERE job=?", (key,))
        db.execute("COMMIT")
    except BaseException:
        db.execute("ROLLBACK")
        raise


def ingest(db, domain, records, leads):
    for record in records:
        db.execute(
            "INSERT OR IGNORE INTO articles VALUES(?,?)",
            (fingerprint([record["source"], record["url"]]), json.dumps(record)),
        )
    for lead in leads:
        key = fingerprint(" ".join(lead["title"].lower().split()))
        if not db.execute("SELECT 1 FROM jobs WHERE key=?", (key,)).fetchone():
            checkpoint(db, key, "DISCOVERED", dict(lead=lead, domain=domain))


def metrics(db):
    result = dict(db.execute("SELECT state,count(*) FROM jobs GROUP BY state"))

    def count(sql):
        return db.execute(sql).fetchone()[0]

    result.update(
        literature_screened=count("SELECT count(*) FROM articles"),
        opportunities=count("SELECT count(*) FROM jobs"),
        reusable_statements=count("SELECT count(*) FROM library"),
        attempted=count("SELECT count(distinct key) FROM events WHERE state='INVESTIGATING'"),
        proofs_found=count("SELECT count(distinct key) FROM events WHERE state='PROOF_FOUND'"),
        verifications=count("SELECT count(distinct key) FROM events WHERE state='VERIFIED'"),
    )
    for start, end in [("INVESTIGATING", "VERIFIED"), ("VERIFIED", "PUBLISHED")]:
        value = db.execute(
            """SELECT avg(b-a) FROM (SELECT key,min(CASE WHEN state=? THEN at END) a,
            min(CASE WHEN state=? THEN at END) b FROM events GROUP BY key)""",
            (start, end),
        ).fetchone()[0]
        if value is not None:
            result[start + "_to_" + end + "_seconds"] = value
    usage = reasoning.stats(db)
    result["mailbox"] = usage
    result["tokens"] = {"input": usage["input_tokens"], "output": usage["output_tokens"]}
    result["released_notes"] = count("SELECT count(distinct key) FROM releases")
    return result
