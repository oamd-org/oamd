"""Durable offline task exchange for external workers."""

import hashlib
import json
import re
import time
import tomllib
import uuid
from contextlib import contextmanager

INPUT_BYTES = 24_000
OUTPUT_TOKEN_TARGET = 2_000
LEASE = 6 * 3600
WINDOW = 24 * 3600
DEFAULT_ROUTES = dict.fromkeys(("screen", "derive", "review", "code"), "research")
ROUTES = DEFAULT_ROUTES.copy()
MODELS = {}


def configure(path):
    """Install a deployment's route names and optional model restrictions at startup."""
    config = tomllib.loads(path.read_text()) if path else {"routes": DEFAULT_ROUTES}
    if set(config) - {"routes", "models"}:
        raise ValueError("unknown worker setting")
    routes = config.get("routes")
    rules = config.get("models", {})
    if not isinstance(routes, dict) or routes.keys() != DEFAULT_ROUTES.keys():
        raise ValueError("expected a route for each role")
    if not all(isinstance(v, str) and re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,63}", v)
               for v in routes.values()):
        raise ValueError("invalid provider identifier")
    if not isinstance(rules, dict) or set(rules) - set(routes.values()):
        raise ValueError("unknown worker route")
    for names in rules.values():
        if not isinstance(names, list) or not names or not all(
            isinstance(name, str) and re.fullmatch(r"[a-zA-Z0-9_./:+-]+[*]?", name)
            for name in names
        ):
            raise ValueError("invalid worker model rule")
    ROUTES.clear()
    ROUTES.update(routes)
    MODELS.clear()
    MODELS.update(rules)


def check_pending_routes(db):
    """Never silently redirect an existing assignment when settings change."""
    if not db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='reasoning_mailbox'"
    ).fetchone():
        return
    for role, provider in db.execute(
        "SELECT DISTINCT role,provider FROM reasoning_mailbox WHERE reply IS NULL"
    ):
        if role not in ROUTES or ROUTES[role] != provider:
            raise BudgetError("pending assignment uses a different route. Restore the previous "
                              "workers.toml and finish outstanding assignments before switching")


def check_model(provider, model):
    if (provider not in ROUTES.values() or not isinstance(model, str)
            or not 1 <= len(model) <= 160 or not model.isprintable() or model != model.strip()):
        raise ValueError("invalid worker identity")
    allowed = MODELS.get(provider)
    if allowed and not any(
        model.startswith(rule[:-1]) if rule.endswith("*") else model == rule for rule in allowed
    ):
        raise ValueError("model does not match ticket provider")


class BudgetError(RuntimeError):
    """Awaiting a supervised reply, or a mailbox limit prevents progress."""


def _schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS reasoning_mailbox(
        request TEXT PRIMARY KEY, job TEXT NOT NULL, role TEXT NOT NULL,
        prompt TEXT NOT NULL, provider TEXT NOT NULL, reply TEXT)""")
    db.execute("""CREATE TABLE IF NOT EXISTS reasoning_claims(
        ticket TEXT PRIMARY KEY, request TEXT NOT NULL, provider TEXT NOT NULL,
        claimed_at INTEGER NOT NULL, finished INTEGER NOT NULL DEFAULT 0)""")
    db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS reasoning_active
        ON reasoning_claims(finished) WHERE finished=0""")
    db.execute("""CREATE TABLE IF NOT EXISTS reasoning_meter(
        provider TEXT PRIMARY KEY, measured_at INTEGER NOT NULL,
        permit INTEGER NOT NULL CHECK(permit IN (0,1)))""")
    db.execute("""CREATE TABLE IF NOT EXISTS reasoning_usage(
        ticket TEXT PRIMARY KEY, job TEXT NOT NULL, model TEXT NOT NULL,
        input_tokens INTEGER, output_tokens INTEGER)""")


@contextmanager
def _write(db):
    _schema(db)
    db.execute("BEGIN IMMEDIATE")
    try:
        yield
        db.execute("COMMIT")
    except BaseException:
        db.execute("ROLLBACK")
        raise


def enqueue(db, job, role, prompt):
    if not job.strip() or not prompt.strip():
        raise ValueError("empty job or prompt")
    provider = ROUTES.get(role)
    if provider is None:
        raise ValueError("unknown reasoning role")
    if len(prompt.encode("utf-8")) > INPUT_BYTES:
        raise BudgetError("prompt exceeds mailbox input limit")
    request = hashlib.sha256(json.dumps([job, role, prompt]).encode()).hexdigest()
    with _write(db):
        db.execute(
            "INSERT OR IGNORE INTO reasoning_mailbox VALUES(?,?,?,?,?,NULL)",
            (request, job, role, prompt, provider),
        )
    return request


def ask(db, job, role, prompt):
    request = enqueue(db, job, role, prompt)
    reply = db.execute(
        "SELECT reply FROM reasoning_mailbox WHERE request=?", (request,)
    ).fetchone()[0]
    if reply is None:
        raise BudgetError("awaiting supervised mailbox reply")
    return reply


def completed_reply(db, job, role, prompt):
    provider = ROUTES.get(role)
    if provider is None:
        raise ValueError("unknown role")
    request = hashlib.sha256(json.dumps([job, role, prompt]).encode()).hexdigest()
    rows = db.execute(
        "SELECT u.model, m.reply FROM reasoning_mailbox m "
        "JOIN reasoning_claims c ON c.request=m.request "
        "JOIN reasoning_usage u ON u.ticket=c.ticket "
        "WHERE m.request=? AND m.job=? AND m.role=? AND m.prompt=? "
        "AND m.provider=? AND c.provider=? AND c.finished=1 AND u.job=?",
        (request, job, role, prompt, provider, provider, job),
    ).fetchall()
    if len(rows) != 1:
        raise ValueError("missing, inconsistent or ambiguous completed reply")
    model, reply = rows[0]
    if not isinstance(reply, str) or not reply.strip() or not isinstance(model, str):
        raise ValueError("invalid completed reply")
    check_model(provider, model)
    return request, model, reply


def pending(db):
    _schema(db)
    rows = db.execute("""SELECT m.request,m.job,m.role,m.prompt,m.provider,c.ticket,c.claimed_at
        FROM reasoning_mailbox m LEFT JOIN reasoning_claims c
        ON m.request=c.request AND c.finished=0
        WHERE m.reply IS NULL ORDER BY m.rowid""")
    result = []
    for request, job, role, prompt, provider, ticket, claimed_at in rows:
        result.append(
            dict(
                request=request,
                job=job,
                role=role,
                prompt=prompt,
                provider=provider,
                ticket=ticket,
                claimed_at=claimed_at,
                expires_at=claimed_at + LEASE if claimed_at is not None else None,
                output_token_target=OUTPUT_TOKEN_TARGET,
            )
        )
    return result


def record_meter(db, provider, allowed, measured_at):
    """Opt a route into external metering. Every grant covers one immediate claim."""
    if provider not in ROUTES.values() or type(allowed) is not bool or type(measured_at) is not int:
        raise ValueError("invalid meter decision")
    with _write(db):
        db.execute(
            "INSERT INTO reasoning_meter VALUES(?,?,?) ON CONFLICT(provider) DO UPDATE "
            "SET measured_at=excluded.measured_at,permit=excluded.permit "
            "WHERE excluded.measured_at>=measured_at",
            (provider, measured_at, int(allowed)),
        )


def claim(db, provider, now=None):
    if provider not in ROUTES.values():
        raise ValueError("unknown reasoning provider")
    now = int(time.time() if now is None else now)
    with _write(db):
        if db.execute("SELECT 1 FROM reasoning_claims WHERE finished=0").fetchone():
            raise BudgetError("a mailbox ticket is active")
        meter = db.execute(
            "SELECT measured_at,permit FROM reasoning_meter WHERE provider=?", (provider,)
        ).fetchone()
        if meter is not None:
            # A deployment may require a one-use grant from its own subscription
            # monitor. Consume it in the same transaction as the ticket.
            measured_at, permit = meter
            if not permit or not 0 <= now - measured_at < 60:
                raise BudgetError("fresh subscription check required")
            db.execute("UPDATE reasoning_meter SET permit=0 WHERE provider=?", (provider,))
        row = db.execute(
            """SELECT request,job,role,prompt FROM reasoning_mailbox
            WHERE provider=? AND reply IS NULL ORDER BY rowid LIMIT 1""",
            (provider,),
        ).fetchone()
        if row is None:
            raise BudgetError("no queued request for provider")
        request, job, role, prompt = row
        key = hashlib.sha256(json.dumps([job, role, prompt]).encode()).hexdigest()
        if role not in ROUTES or ROUTES[role] != provider or key != request:
            raise ValueError("assignment does not match request or configured route")
        ticket = uuid.uuid4().hex
        db.execute(
            "INSERT INTO reasoning_claims(ticket,request,provider,claimed_at) VALUES(?,?,?,?)",
            (ticket, request, provider, now),
        )
    return dict(
        ticket=ticket,
        request=request,
        job=job,
        role=role,
        prompt=prompt,
        provider=provider,
        claimed_at=now,
        expires_at=now + LEASE,
        output_token_target=OUTPUT_TOKEN_TARGET,
    )


def recover(db, ticket, now=None):
    """Explicitly release an expired claim, preserving its assignment history."""
    now = int(time.time() if now is None else now)
    with _write(db):
        updated = db.execute(
            """UPDATE reasoning_claims SET finished=1
            WHERE ticket=? AND finished=0 AND claimed_at<=?""",
            (ticket, now - LEASE),
        )
        if updated.rowcount != 1:
            raise BudgetError("no expired active ticket")


def complete(db, ticket, model, reply, input_tokens=None, output_tokens=None):
    if not isinstance(model, str) or not model.strip():
        raise ValueError("model identity required")
    if not isinstance(reply, str) or not reply.strip():
        raise ValueError("reply required")
    for value in (input_tokens, output_tokens):
        if value is not None and (type(value) is not int or value < 0):
            raise ValueError("invalid token count")
    with _write(db):
        row = db.execute(
            """SELECT c.request,c.provider,c.finished,m.job,m.reply
            FROM reasoning_claims c JOIN reasoning_mailbox m ON c.request=m.request
            WHERE c.ticket=?""",
            (ticket,),
        ).fetchone()
        if row is None:
            raise BudgetError("unknown ticket")
        request, provider, finished, job, saved_reply = row
        check_model(provider, model)
        if finished:
            usage = db.execute(
                "SELECT model,input_tokens,output_tokens FROM reasoning_usage WHERE ticket=?",
                (ticket,),
            ).fetchone()
            if usage == (model, input_tokens, output_tokens) and saved_reply == reply:
                return
            raise BudgetError("ticket is already closed")
        db.execute("UPDATE reasoning_mailbox SET reply=? WHERE request=?", (reply, request))
        db.execute(
            "INSERT INTO reasoning_usage VALUES(?,?,?,?,?)",
            (ticket, job, model, input_tokens, output_tokens),
        )
        db.execute("UPDATE reasoning_claims SET finished=1 WHERE ticket=?", (ticket,))


def stats(db):
    _schema(db)
    count, known_in, known_out, total_in, total_out = db.execute(
        """SELECT count(*),count(input_tokens),count(output_tokens),
        coalesce(sum(input_tokens),0),coalesce(sum(output_tokens),0) FROM reasoning_usage"""
    ).fetchone()
    return dict(
        total_usd=0,
        replies=count,
        input_tokens=total_in if count == known_in else None,
        output_tokens=total_out if count == known_out else None,
        unknown_input_counts=count - known_in,
        unknown_output_counts=count - known_out,
        pricing="External usage unmeasured. No direct model API.",
        active=db.execute("SELECT count(*) FROM reasoning_claims WHERE finished=0").fetchone()[0],
        queued=db.execute("SELECT count(*) FROM reasoning_mailbox WHERE reply IS NULL").fetchone()[
            0
        ],
        claims_24h={
            p: db.execute(
                "SELECT count(*) FROM reasoning_claims WHERE provider=? AND claimed_at>?",
                (p, int(time.time()) - WINDOW),
            ).fetchone()[0]
            for p in sorted(set(ROUTES.values()))
        },
    )


def models():
    providers = set(ROUTES.values())
    return dict(routes=ROUTES.copy(), models=MODELS.copy(),
                mode="solo" if len(providers) == 1 else "delegated")
