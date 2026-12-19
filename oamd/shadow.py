"""Offline two-repository delivery rehearsal. No remote, release or credentials."""

import io
import json
import os
import subprocess
import tarfile
import tempfile
from pathlib import Path

from . import publisher, snapshots

_TAG = "private-reproductions-v1"


def _git(folder, *args):
    # Only new temporary repositories are used. Ignore inherited credentials,
    # work trees, remotes, host hooks, signing rules and Git configuration.
    return subprocess.run(
        [
            "git",
            "-c",
            "core.hooksPath=/dev/null",
            "-c",
            "user.name=OAMD Shadow",
            "-c",
            "user.email=shadow@localhost",
            *args,
        ],
        cwd=folder,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=True,
        timeout=60,
        env={
            "PATH": "/usr/bin:/bin",
            "HOME": str(folder),
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_ALLOW_PROTOCOL": "",
            "GIT_TERMINAL_PROMPT": "0",
        },
    ).stdout


def _read(folder, branch, tag=_TAG):
    head = _git(folder, "rev-parse", "refs/heads/" + branch).decode().strip()
    if _git(folder, "rev-parse", "refs/tags/" + tag).decode().strip() != head:
        raise ValueError("local revision references diverged")
    files = {}
    with tarfile.open(fileobj=io.BytesIO(_git(folder, "archive", "--format=tar", head))) as archive:
        for member in archive:
            if member.isfile():
                files[member.name] = archive.extractfile(member).read()
    return head, files


def _install(folder, branch, files, tag=_TAG):
    if not folder.exists():
        folder.mkdir()
        _git(folder, "init", "--template=", "--initial-branch=" + branch)
        for name, data in files.items():
            path = folder / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        _git(folder, "add", "--all")
        _git(folder, "commit", "-m", tag)
        _git(folder, "tag", tag)
    head, actual = _read(folder, branch, tag)
    if actual != files:
        raise ValueError("immutable rehearsal tag has different bytes")
    return head


def rehearse(root):
    """Check a completed private dry run, then interrupt and resume a local pair."""
    site = Path(root) / "site"
    rows = json.loads((site / "catalogue.json").read_text())
    if len(rows) != 5:
        raise ValueError("expected all five benchmark records")
    records, pages = snapshots.split(site, rows, _TAG, shadow=True)
    for item in rows:
        package = site / "research" / item["id"]
        report = json.loads((package / "verification/report.json").read_text())
        publisher.proof_gate(package, item, report)
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "archive"
        web = Path(tmp) / "web"
        # Boundary of the interruption. Only the archive exists at this point.
        initial = _install(source, "records", records)
        if web.exists():
            raise ValueError("website created before archive validation")
        # Restart from immutable input, reading the tagged repository again.
        if _install(source, "records", records) != initial:
            raise ValueError("rehearsal did not reuse the archive")
        archived = _read(source, "records")[1]
        snapshots.compare(archived, pages, _TAG, shadow=True)
        deployed = _install(web, "gh-pages", pages)
        retrieved = _read(web, "gh-pages")[1]
        shared = snapshots.compare(archived, retrieved, _TAG, shadow=True)
        if _install(web, "gh-pages", pages) != deployed:
            raise ValueError("site retry changed the revision")
        # Deliberate corruption only in a disposable dictionary.
        bad = dict(retrieved)
        bad["research/BENCH-01/paper/main.pdf"] += b"changed"
        try:
            snapshots.compare(archived, bad, _TAG, shadow=True)
        except ValueError:
            pass
        else:
            raise ValueError("altered download was accepted")
    result = dict(
        mode="offline-rehearsal",
        published=False,
        records=len(rows),
        shared_files=shared,
        archive_commit=initial,
        site_commit=deployed,
        archive_reused=True,
        site_reused=True,
        altered_pdf="rejected",
        manifest_sha256=snapshots.digest(records["snapshot.json"]),
    )
    dest = Path(root) / "shadow"
    dest.mkdir(exist_ok=True)
    (dest / "snapshot.json").write_bytes(records["snapshot.json"])
    (dest / "report.json").write_text(json.dumps(result, indent=2) + "\n")
    return result
