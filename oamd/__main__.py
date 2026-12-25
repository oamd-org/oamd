import argparse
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

from . import formal_verification as formal
from . import orchestrator, published, reasoning, review, shadow, state, website
from .discovery import ROOT, today


def replay(check, *inputs):
    """Separate a study that fails from a check that could not run or finish."""
    try:
        return check(*inputs)
    except (formal.Stopped, FileNotFoundError) as error:
        raise published.NotChecked(str(error)) from error
    except subprocess.TimeoutExpired as error:
        raise published.NotChecked(f"a step exceeded {error.timeout:.0f} seconds") from error
    except KeyError as error:
        raise published.Failed(f"missing entry {error}") from error
    except ValueError as error:
        raise published.Failed(str(error)) from error


def doctor():
    tools = {
        name: shutil.which(name)
        for name in ["uv", "git", "bwrap", "prlimit", "systemd-run"]
    }
    return dict(
        tools=tools,
        proof_runner=published.runner(),
        credentials={
            k: bool(os.getenv(k))
            for k in (
                "OAMD_GITHUB_TOKEN",
                "OAMD_REPO",
                "OAMD_SITE_REPO",
                "OAMD_SITE_TOKEN",
                "OPENALEX_API_KEY",
            )
        },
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
    os.umask(0o077)
    workers = os.getenv("OAMD_WORKERS")
    folder = Path(os.getenv("OAMD_DATA") or Path.home() / "data/oamd").expanduser().resolve()
    local = folder / "workers.toml"
    settings = Path(workers).expanduser() if workers else None
    if settings is None and os.path.lexists(local):
        settings = local
    try:
        reasoning.configure(settings)
    except (OSError, ValueError) as error:
        raise RuntimeError("Invalid or unreadable worker configuration. Check "
                           "OAMD_WORKERS or the data directory's workers.toml.") from error
    parser = argparse.ArgumentParser(description="OAMD research controller")
    parser.add_argument(
        "command",
        choices=[
            "doctor",
            "shadow",
            "recheck-study",
            "recheck-edition",
            "rehearse-study",
            "study-enqueue",
            "study-next",
            "study-list",
            "rehearsal-enqueue",
            "rehearsal-next",
            "rehearsal-list",
            "rehearsal-catalogue",
            "rehearsal-inventory",
            "benchmark",
            "empty-site",
            "status",
            "models",
            "enqueue",
            "archive-lead",
            "pending",
            "claim",
            "complete",
            "recover",
            "qualify",
            "cycle",
            "backup",
            "retry-delivery",
            "correct",
            "retract",
        ],
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="offline benchmark and site preview only"
    )
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--record", type=Path)
    parser.add_argument("--manifest-sha256")
    parser.add_argument("--audit", type=Path)
    parser.add_argument("--expanded", type=Path)
    parser.add_argument("--correspondence", type=Path)
    parser.add_argument("--seal", type=Path)
    parser.add_argument("--seal-sha256")
    parser.add_argument("--study-sha256")
    parser.add_argument("--id")
    parser.add_argument("--reason")
    parser.add_argument("--job")
    parser.add_argument("--role", choices=reasoning.ROUTES)
    parser.add_argument("--provider", choices=sorted(set(reasoning.ROUTES.values())))
    parser.add_argument("--ticket")
    parser.add_argument("--model")
    parser.add_argument("--input-tokens", type=int)
    parser.add_argument("--output-tokens", type=int)
    args = parser.parse_args()
    if args.command == "enqueue" and not (args.job and args.role):
        parser.error("enqueue needs --job and --role")
    if args.command == "claim" and not args.provider:
        providers = set(reasoning.ROUTES.values())
        if len(providers) != 1:
            parser.error("claim needs --provider when multiple routes are configured")
        args.provider = next(iter(providers))
    if args.command in {"complete", "recover"} and not args.ticket:
        parser.error("missing --ticket")
    if args.command == "complete" and not args.model:
        parser.error("missing --model")
    cfg = tomllib.loads((ROOT / "configuration/operation.toml").read_text())
    if args.command.startswith(("study-", "rehearsal-")) and args.dry_run:
        parser.error("study commands cannot use --dry-run")
    if args.command in ("rehearsal-catalogue", "rehearsal-inventory") and not args.plan:
        parser.error(f"{args.command} needs --plan with saved evidence pins")
    if args.command == "study-enqueue" and not (args.plan and args.archive and args.audit):
        parser.error("study-enqueue needs --plan, --archive and --audit")
    if args.command == "rehearsal-enqueue" and not all((
        args.study_sha256, args.expanded, args.correspondence, args.seal, args.seal_sha256
    )):
        parser.error("rehearsal-enqueue needs --study-sha256 --expanded "
                     "--correspondence --seal --seal-sha256")
    if args.command in ("study-list", "rehearsal-list"):
        from . import study_queue

        return study_queue.snapshot(folder / "oamd.sqlite", rehearsals=args.command == "rehearsal-list")
    if args.command == "rehearse-study":
        from . import rehearsal

        paths = (args.plan, args.archive, args.audit, args.expanded, args.correspondence, args.seal)
        if args.dry_run or not all(paths) or not args.seal_sha256:
            parser.error("rehearse-study needs --plan --archive --audit --expanded "
                         "--correspondence --seal --seal-sha256")
        return rehearsal.run(*paths, args.seal_sha256, ROOT / "build/rehearsals")
    if args.command == "recheck-edition":
        from . import edition

        if not args.record or args.dry_run:
            parser.error("recheck-edition needs --record")
        result = replay(edition.recheck_directory, args.record.absolute(), args.manifest_sha256,
                        lambda line: print(line, file=sys.stderr, flush=True))
        if result.get("scope") == "formal-replay-only":  # the earlier oamd-edition-v1 layout
            return result
        return published.summary(result, bool(args.manifest_sha256))
    if args.command == "recheck-study":
        from .study import study

        if not (args.plan and args.archive and args.audit) or args.dry_run:
            parser.error("recheck-study needs --plan, --archive and --audit")
        return replay(study, args.plan, args.archive, args.audit, ROOT / "build/studies")
    if args.command == "shadow":
        return shadow.rehearse(ROOT / "build/dry-run")
    if args.command == "doctor":
        return doctor()
    if args.dry_run or args.command == "benchmark":
        return orchestrator.benchmark(
            ROOT / ("build/dry-run" if args.dry_run else "build/benchmark")
        )
    if args.command == "empty-site":
        site = ROOT / "build/public"
        if (site / "research").exists():
            raise RuntimeError("use a clean build/public")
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
                return rehearsal_queue.run_one(db, folder)
            if args.command.startswith("study-"):
                from . import study, study_queue

                study_queue.setup(db)
                if args.command == "study-enqueue":
                    return study_queue.submit(db, *study.inputs(args.plan, args.archive, args.audit))
                return study_queue.run_one(db, folder / "studies")
            if args.command == "retry-delivery":
                return state.retry_delivery(db, args.id)
            if args.command == "archive-lead":
                return state.archive_lead(db, args.job, args.reason)
            if args.command == "enqueue":
                return {
                    "request": reasoning.enqueue(
                        db, args.job, args.role, sys.stdin.read(reasoning.INPUT_BYTES + 1)
                    )
                }
            if args.command == "pending":
                return reasoning.pending(db)
            if args.command == "claim":
                return reasoning.claim(db, args.provider)
            if args.command == "complete":
                reply = sys.stdin.read(64001)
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
                return orchestrator.cycle(db, cfg, folder)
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


if __name__ == "__main__":
    try:
        result = main()
        print(result if isinstance(result, str) else json.dumps(result, indent=2))
        if isinstance(result, dict) and result.get("state") == "FAILED":
            sys.exit(1)
    except published.Failed as exc:
        print("FAIL:", exc, file=sys.stderr)
        sys.exit(1)
    except published.NotChecked as exc:
        print("NOT CHECKED:", exc, "This says nothing about the proof.", file=sys.stderr)
        sys.exit(2)
    except (OSError, RuntimeError, ValueError, KeyError, sqlite3.Error) as exc:
        print(
            type(exc).__name__,
            str(exc)
            if isinstance(exc, (RuntimeError, OSError))
            else "check configuration or job logs",
            file=sys.stderr,
        )
        sys.exit(1)
