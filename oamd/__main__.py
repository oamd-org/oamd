import fcntl
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time
import tomllib
from pathlib import Path

from . import (
    __version__,
    commands,
    orchestrator,
    published,
    reasoning,
    review,
    shadow,
    show,
    state,
    website,
)
from .discovery import ROOT, today


def replay(check, *inputs):
    """Separate a study that fails from a check that could not run or finish."""
    try:
        return check(*inputs)
    except (KeyError, ValueError, OSError, subprocess.TimeoutExpired) as error:
        verdict = published.NotChecked if published.could_not_run(error) else published.Failed
        raise verdict(show.problem(error)) from error


def doctor():
    tools = {
        name: shutil.which(name)
        for name in ["uv", "git", "bwrap", "prlimit", "systemd-run"]
    }
    return dict(
        oamd=__version__,
        tools=tools,
        proof_runner=published.installation(),
        optional_keys={"OPENALEX_API_KEY": bool(os.getenv("OPENALEX_API_KEY"))},
        python=sys.version.split()[0],
        free_gib=shutil.disk_usage(ROOT).free // 2**30,
    )


def backup(db, folder):
    dest = folder / "backups" / str(time.time_ns())
    dest.mkdir(parents=True)
    copy = sqlite3.connect(dest / "oamd.sqlite")
    try:
        db.backup(copy)
    finally:
        copy.close()
    for name in ("research", "studies", "rehearsals"):
        if (folder / name).exists():
            shutil.copytree(folder / name, dest / name, symlinks=True)
    return dict(backup=str(dest))


def revise(db, identifier, kind, reason):
    row = db.execute(
        """SELECT key,data FROM jobs WHERE state IN ('PUBLISHED','CORRECTED')
        AND json_extract(data,'$.item.id')=?""",
        (identifier,),
    ).fetchone()
    if not row:
        raise ValueError("no matching active release")
    key, payload = row
    data = json.loads(payload)
    notice = kind + " - " + review.prose(reason, 500)
    data.update(action=kind, notice=notice)
    data["item"]["revision"] += 1
    data["item"]["date"] = today()
    # A separate editorial notice leaves the reviewed claim and limitations intact.
    data["evidence"]["binding"] = state.fingerprint(data["item"])
    state.checkpoint(db, key, "RELEASE_READY", data, notice)
    return dict(id=identifier, queued=kind)


def main():
    return run(commands.parse(sys.argv[1:]))


def ask(what):
    """Read standard input, and say so when a person is at the keyboard."""
    if sys.stdin.isatty():
        print(f"Type or paste the {what}, then press Enter and Ctrl-D.", file=sys.stderr)
    return sys.stdin


def run(args):
    os.umask(0o077)
    if args.command is None:
        return commands.OVERVIEW.rstrip()
    workers = os.getenv("OAMD_WORKERS")
    folder = Path(os.getenv("OAMD_DATA") or Path.home() / "data/oamd").expanduser().resolve()
    local = folder / "workers.toml"
    settings = Path(workers).expanduser() if workers else None
    if settings is None and os.path.lexists(local):
        settings = local
    try:
        reasoning.configure(settings)
    except (OSError, ValueError) as error:
        raise RuntimeError(f"Invalid or unreadable worker configuration in {settings}: "
                           f"{show.problem(error)}") from error
    if args.command == "claim":
        queues = sorted(set(reasoning.ROUTES.values()))
        if not args.provider and len(queues) == 1:
            args.provider = queues[0]
        if args.provider not in queues:
            commands.fail("claim", "choose a queue with --provider: " + ", ".join(queues))
    cfg = tomllib.loads((ROOT / "configuration/operation.toml").read_text())
    if args.command in ("study-list", "rehearsal-list"):
        from . import study_queue

        return study_queue.snapshot(folder / "oamd.sqlite", rehearsals=args.command == "rehearsal-list")
    if args.command == "rehearse-study":
        from . import rehearsal

        paths = (args.plan, args.archive, args.audit, args.expanded, args.correspondence, args.seal)
        return replay(rehearsal.run, *paths, args.seal_sha256, ROOT / "build/rehearsals")
    if args.command == "recheck":
        from . import edition

        with show.Progress() as say:
            result = replay(edition.recheck_directory, args.record.absolute(),
                            args.manifest_sha256, say)
        if args.json:
            return dict(result, verdict="PASS", compared=bool(args.manifest_sha256))
        if result.get("scope") == "formal-replay-only":  # the earlier oamd-edition-v1 layout
            return result
        return published.summary(result, bool(args.manifest_sha256))
    if args.command == "recheck-study":
        from .study import study

        return replay(study, args.plan, args.archive, args.audit, ROOT / "build/studies")
    if args.command == "try-lean":
        from . import draft

        return replay(draft.compile_draft, args.file, args.audit)
    if args.command == "shadow":
        if not (ROOT / "build/dry-run/site/catalogue.json").exists():
            raise RuntimeError("There is no dry run to rehearse yet. "
                               "Run bin/oamd cycle --dry-run first.")
        return shadow.rehearse(ROOT / "build/dry-run")
    if args.command == "doctor":
        return doctor()
    if args.dry_run or args.command == "benchmark":
        build = ROOT / ("build/dry-run" if args.dry_run else "build/benchmark")
        with show.Progress() as say:
            return dict(orchestrator.benchmark(build, say), folder=str(build))
    if args.command == "empty-site":
        site = ROOT / "build/public"
        if (site / "research").exists():
            raise RuntimeError("build/public already holds studies. Move it away first.")
        website.render(site, [], {}, preview=False, repo="oamd-org/research")
        from .sitecheck import check_site

        check_site(site)
        return dict(path=str(site))
    if args.command == "models":
        origin = "OAMD_WORKERS" if workers else "workers.toml" if settings else "default"
        return dict(reasoning.models(), source=origin)
    if args.command == "status" and not (folder / "oamd.sqlite").exists():
        return dict(
            initialized=False,
            data=str(folder),
            mode=cfg["mode"],
            qualified=False,
            publish_enabled=cfg["publish"],
        )
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (folder / "worker.lock").open("a") as lock:
        if args.command != "status":
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        db = state.connect(folder / "oamd.sqlite")
        try:
            if args.command in {"enqueue", "claim", "complete", "cycle"}:
                reasoning.check_pending_routes(db)
            if args.command.startswith("rehearsal-"):
                from . import rehearsal, rehearsal_queue, study_queue

                study_queue.setup(db)
                rehearsal_queue.setup(db)
                if args.command in ("rehearsal-catalogue", "rehearsal-inventory"):
                    from . import preflight, study

                    pins = json.loads(study.read_file(args.plan, 65536),
                                      object_pairs_hook=study.unique_pairs)
                    if args.command == "rehearsal-inventory":
                        from . import edition

                        return edition.inventory(db, folder, pins)
                    return preflight.install(db, folder, pins, ROOT / "build/private-collections")
                if args.command == "rehearsal-enqueue":
                    extras = rehearsal.review_inputs(args.expanded, args.correspondence,
                                                     args.seal, args.seal_sha256)
                    return rehearsal_queue.submit(db, folder, args.study_sha256, *extras)
                return replay(rehearsal_queue.run_one, db, folder)
            if args.command.startswith("study-"):
                from . import study, study_queue

                study_queue.setup(db)
                if args.command == "study-enqueue":
                    return study_queue.submit(db, *study.inputs(args.plan, args.archive, args.audit))
                return replay(study_queue.run_one, db, folder / "studies")
            if args.command == "retry-delivery":
                return state.retry_delivery(db, args.id)
            if args.command == "archive-lead":
                return state.archive_lead(db, args.job, args.reason)
            if args.command == "enqueue":
                return {
                    "request": reasoning.enqueue(
                        db, args.job, args.role, ask("task").read(reasoning.INPUT_BYTES + 1)
                    )
                }
            if args.command == "pending":
                return reasoning.pending(db)
            if args.command == "claim":
                return reasoning.claim(db, args.provider)
            if args.command == "complete":
                reply = ask("answer").read(64001)
                if len(reply) > 64000:
                    raise ValueError("oversized reply")
                reasoning.complete(
                    db, args.ticket, args.model, reply, args.input_tokens, args.output_tokens
                )
                return {"completed": args.ticket}
            if args.command == "recover":
                reasoning.recover(db, args.ticket)
                return {"recovered": args.ticket}
            if args.command == "qualify":
                return orchestrator.qualify(db, folder)
            if args.command == "backup":
                return backup(db, folder)
            if args.command == "cycle":
                if cfg["publish"] is not False:
                    raise RuntimeError(
                        "This version cannot publish. Set publish = false in "
                        "configuration/operation.toml."
                    )
                if cfg["mode"] == "research":
                    last = db.execute(
                        "SELECT value FROM settings WHERE key='backup_day'"
                    ).fetchone()
                    if not last or last[0] != today():
                        backup(db, folder)
                        db.execute(
                            "INSERT OR REPLACE INTO settings VALUES('backup_day',?)", (today(),)
                        )
                with show.Progress() as say:
                    result = orchestrator.cycle(db, cfg, folder, say)
                if "reproductions" in result:
                    result["folder"] = str(folder / "benchmark")
                return result
            if args.command in ("correct", "retract"):
                return revise(
                    db,
                    args.id,
                    "CORRECTED" if args.command == "correct" else "RETRACTED",
                    args.reason,
                )
            return dict(
                state.metrics(db),
                qualified=orchestrator.qualified(db),
                mode=cfg["mode"],
                publish_enabled=cfg["publish"],
                uptime_s=int(float(Path("/proc/uptime").read_text().split()[0])),
                load_average=os.getloadavg(),
                data=str(folder),
                last_events=db.execute(
                    "SELECT key,state,detail,at FROM events ORDER BY rowid DESC LIMIT 5"
                ).fetchall(),
            )
        finally:
            db.close()


def start():
    args = commands.parse(sys.argv[1:])
    try:
        result = run(args)
        if args.json:
            print(json.dumps(result, indent=2))
        else:
            print(show.render(args.command, result))
        failed = isinstance(result, dict) and result.get("state") == "FAILED"
        if args.command == "try-lean":
            failed = not result["complete"]
        if args.command == "doctor":
            failed = not result["proof_runner"]["ready"]
        return 1 if failed else 0
    except published.Failed as error:
        verdict, code, extra = "FAIL", 1, ""
        reason = str(error)
        if args.command == "recheck":
            extra = show.nearby(args.record)
        show.report(verdict, reason, "red", extra)
    except published.NotChecked as error:
        verdict, code, extra = "NOT CHECKED", 2, ""
        reason = str(error).rstrip(".")
        subject = "draft" if args.command == "try-lean" else "study"
        if args.command == "recheck" and (way := show.direct(reason, args.record)):
            extra = show.advice(reason) + "\n\n" + way
        show.report(verdict, f"{reason}. This says nothing about the {subject}.", "yellow", extra)
    except (OSError, RuntimeError, ValueError, KeyError, sqlite3.Error,
            subprocess.SubprocessError) as error:
        show.report("Error", show.problem(error), "red")
        return 1
    except KeyboardInterrupt:
        print("\nStopped before the end. No result was reached.", file=sys.stderr)
        return 130
    if args.json:
        print(json.dumps(dict(verdict=verdict, reason=reason), indent=2))
    return code


if __name__ == "__main__":
    sys.exit(start())
