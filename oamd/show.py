"""Turn results and errors into text for people. `--json` prints the same results in full.

Nothing here decides anything. Titles, tasks and tool output can come from strangers, so
every line passes through `clean` before it reaches a terminal.
"""

import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
from pathlib import Path

from .commands import STUDY
from .discovery import ROOT

FETCH = "git clone https://github.com/oamd-org/research.git ../oamd-research"
AGENT = (
    "Something around OAMD, probably your coding agent, runs commands in a sandbox of its own,\n"
    "and the proof sandbox cannot start inside it. Allow this command to run outside the\n"
    "agent's sandbox, or run it in your own terminal."
)
# What a message contains when systemd, or your session in it, is out of reach.
SESSION = ("user scope bus", "/usr/bin/systemd-run")
# The first matching fragment of a message decides which next step is suggested.
ADVICE = (
    ("Run bin/bootstrap", ""),
    ("local transport: Operation not permitted", AGENT),
    ("No usable temporary directory", AGENT),
    (
        "Read-only file system",
        "Nothing can be written there. A coding agent often allows writing only "
        "inside the\nproject. Allow this command to run outside the agent's sandbox, or set "
        "OAMD_DATA to a\nfolder that it may use.",
    ),
    (
        "user scope bus",
        "Lean runs inside your systemd user session, and there is none here. The closed sandbox\n"
        "of a coding agent often has none, even on a computer that runs systemd. Containers and\n"
        "shells opened with su or sudo have none either. Use your own terminal, after logging in\n"
        "at the screen or over SSH.",
    ),
    ("execute /usr/bin/bwrap", "Install Bubblewrap. On Ubuntu: sudo apt install bubblewrap"),
    ("/usr/bin/systemd-run", "The proof checks need Linux with systemd."),
    (
        "bwrap:",
        "Bubblewrap could not start its sandbox. Usually a system policy forbids\n"
        "unprivileged user namespaces. OAMD never runs a proof without the sandbox, so ask\n"
        "whoever manages this computer.",
    ),
    (
        "is not a study folder",
        f"To fetch the published studies: {FETCH}\n"
        f"Then name one of them:          bin/oamd recheck {STUDY}",
    ),
    ("missing file: SHA256SUMS", f"Name the folder of one study, for example {STUDY}"),
    (
        "unexpected file or folder",
        "The folder holds something that is not part of the study. Remove it or use a fresh copy.",
    ),
    (
        "file differs from its manifest",
        "This file is not the one the study lists. If you edited it, "
        "use a fresh copy.\nIf you did not, please report it: "
        "https://github.com/oamd-org/research/issues/new/choose",
    ),
    (
        "): Main.lean:",
        "To read everything Lean says, run bin/oamd try-lean with that Main.lean.",
    ),
    (
        "): Audit.lean:",
        "To read everything Lean says, run bin/oamd try-lean Main.lean --audit Audit.lean.",
    ),
    ("bad study plan", "The plan needs exactly the fields shown in docs/studies.md."),
    ("missing paper", "The archive has no PDF under the name given in the plan."),
    ("expected manifest digest", "Check that the value belongs to this study and this version."),
    (
        "other Lean or Mathlib versions",
        "This version of OAMD can only check studies made with the versions in its lean folder.",
    ),
    (
        "research requires qualification",
        "Run bin/oamd qualify first. To see worked examples instead, run bin/oamd cycle --dry-run.",
    ),
    (
        "no queued request",
        "Nothing is waiting in this queue. To see every open task: bin/oamd pending",
    ),
    ("a mailbox ticket is active", "One task is handled at a time. To see it: bin/oamd pending"),
    (
        "awaiting supervised mailbox reply",
        "A task needs an answer first. Take it with bin/oamd claim, "
        "hand in the answer with\nbin/oamd complete, then run this command again.",
    ),
    (
        "no expired active ticket",
        "A ticket can be released six hours after it was claimed. To see when: bin/oamd pending",
    ),
    ("unknown ticket", "To see the open tickets: bin/oamd pending"),
    (
        "model does not match",
        "The worker settings limit which models may answer. To see them: bin/oamd models",
    ),
    ("worker configuration", "docs/agents.md shows a complete example of the file."),
    (
        "unreviewed input digest",
        "The digests in the plan are not those of these files. Compare them with sha256sum.",
    ),
)


def clean(text):
    """Drop terminal control codes. Text from a study must not be able to imitate a verdict."""
    return "".join(
        c if c.isprintable() or c in "\n\t" else " " if c.isspace() else "\ufffd" for c in str(text)
    )


def paint(text, colour, stream):
    """Colour the first word where the terminal allows it. The word itself carries the meaning."""
    if not stream.isatty() or os.getenv("NO_COLOR") or os.getenv("TERM") == "dumb":
        return text
    word = re.match(r"NOT CHECKED|Not ready|\w+", text)
    code = {"green": 32, "red": 31, "yellow": 33}[colour]
    return f"\033[1;{code}m{word[0]}\033[0m{text[word.end() :]}" if word else text


def advice(message):
    return next((text for fragment, text in ADVICE if fragment in message), "")


def nearby(folder):
    """Name a study inside a folder that holds several, such as the whole collection."""
    found = sorted(
        {
            path.parent
            for pattern in ("*/SHA256SUMS", "*/*/SHA256SUMS")
            for path in Path(folder).glob(pattern)
        }
    )
    if not found:
        return ""
    return (
        "This is a collection, not one study. Name a study inside it, for example\n"
        + os.path.normpath(found[0])
    )


def direct(reason, folder=None):
    """Where there is no user session, show how to check a published study without OAMD."""
    if not any(part in reason for part in SESSION):
        return ""
    study, number = "a published study, for example study 10,", "10"
    if folder:
        try:
            name = json.loads((Path(folder) / "metadata.json").read_text())["id"]
        except (OSError, ValueError, KeyError, TypeError):
            return ""
        if not re.fullmatch(r"OAMD-[0-9]{4}-[0-9]{4}", str(name)):
            return ""  # It is not a published study.
        number = name.removeprefix("OAMD-2026-").lstrip("0")
        study = "study " + number
    lines = [f"You can check {study} without OAMD:"]
    tools = ROOT / ".cache/tools/usr/bin"
    if (tools / "lake").is_file():
        lines.append(f'  export PATH="{tools}:$PATH"')
    elif not shutil.which("lake"):
        lines = [f"You can check {study} without OAMD,",
                 "once you have Lean (https://lean-lang.org/install/):"]
    return "\n".join([
        *lines,
        f"  {FETCH}",
        "  cd ../oamd-research",
        f"  python3 scripts/replay.py {number}",
        "Skip the git line if you already have that folder. This way checks the files in it and\n"
        "does not have OAMD's own sandbox: nothing limits its time and memory or keeps it off\n"
        "the network.",
    ])


def problem(error):
    """One readable sentence for an error, without its Python type."""
    if isinstance(error, BlockingIOError):
        return (
            "Another OAMD command is using this data folder. Wait for it to finish.\n"
            "study-list and rehearsal-list work in the meantime."
        )
    if isinstance(error, sqlite3.Error):
        return f"The database in the data folder could not be used: {error}"
    if isinstance(error, subprocess.TimeoutExpired):
        return f"A step was stopped after {error.timeout:.0f} seconds."
    if isinstance(error, subprocess.CalledProcessError):
        return f"A step failed (exit {error.returncode}): {' '.join(map(str, error.cmd))[:300]}"
    if isinstance(error, OSError) and error.filename:
        return f"{error.strerror}: {error.filename}"
    if isinstance(error, json.JSONDecodeError):
        return f"This is not valid JSON: {error}"
    if isinstance(error, UnicodeDecodeError):
        return "A file is not valid UTF-8 text."
    if isinstance(error, KeyError):
        return f"missing entry {error}"
    return str(error) or type(error).__name__


def report(label, message, colour, extra=""):
    """Print an error and, where one is known, the next step."""
    lines = [paint(f"{label}: {clean(message)}", colour, sys.stderr)]
    lines += filter(None, [clean(extra) or advice(message)])
    print("\n".join(lines), file=sys.stderr)


class Progress:
    """Print each step with the time since the start. On a terminal, keep the clock running."""

    def __init__(self, stream=None):
        self.stream, self.start = stream or sys.stderr, time.monotonic()
        self.done, self.ticker = threading.Event(), None

    def elapsed(self):
        minutes, seconds = divmod(int(time.monotonic() - self.start), 60)
        return f"{minutes:3}:{seconds:02}"

    def __call__(self, line):
        self.close()
        text = clean(line).replace("\n", "\n" + " " * 8)
        print(f"{self.elapsed()}  {text}", file=self.stream, flush=True)
        if self.stream.isatty():
            self.done.clear()
            self.ticker = threading.Thread(target=self.tick, daemon=True)
            self.ticker.start()

    def tick(self):
        while not self.done.wait(1):
            print(f"\r{self.elapsed()}  still working", end="", file=self.stream, flush=True)

    def close(self):
        if self.ticker:
            self.done.set()
            self.ticker.join()
            self.ticker = None
            print("\r\033[K", end="", file=self.stream, flush=True)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


def stamp(seconds):
    return time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(seconds))


def table(rows, indent="  "):
    """Align every column except the last."""
    rows = [[str(cell) for cell in row] for row in rows]
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]) - 1)] if rows else []
    return "\n".join(
        (
            indent
            + "  ".join(
                [cell.ljust(width) for cell, width in zip(row, widths, strict=False)] + [row[-1]]
            )
        ).rstrip()
        for row in rows
    )


def fields(result):
    """The fallback for commands that mostly serve scripts."""

    def plain(value):
        if isinstance(value, bool) or value is None:
            return {True: "yes", False: "no", None: "-"}[value]
        return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)

    return table([key.replace("_", " "), plain(value)] for key, value in result.items())


def doctor(result):
    names = {
        "uv": ("uv", "install it from https://docs.astral.sh/uv/"),
        "git": ("Git", "sudo apt install git"),
        "bwrap": ("Bubblewrap", "sudo apt install bubblewrap"),
        "prlimit": ("prlimit", "part of the util-linux package"),
        "systemd-run": ("systemd", "the proof checks need Linux with systemd"),
    }
    rows = [
        ("ok" if path else "missing", names[tool][0], path or names[tool][1])
        for tool, path in result["tools"].items()
    ]
    runner = result["proof_runner"]
    started = "lean" in runner
    version = re.search(r"version ([^,)]+)", runner.get("lean", ""))
    rows += [
        ("ok", "Python", result["python"]),
        (
            "ok" if started else "failed",
            "Lean",
            f"{version[1] if version else runner['lean']}, started inside the sandbox"
            if started
            else "did not start inside the sandbox",
        ),
    ]
    if started:
        rows.append(
            ("ok", "Mathlib", "complete") if runner["ready"] else ("failed", "Mathlib", "incomplete")
        )
    rows.append(
        ("", "Disk", f"{result['free_gib']} GiB free. A full installation uses about 12 GB.")
    )
    if runner["ready"]:
        end = paint("Ready. Proofs can be checked on this computer.", "green", sys.stdout)
        end += f"\nNext: bin/oamd recheck {STUDY}"
    else:
        end = paint("Not ready. Proofs cannot be checked here yet.", "yellow", sys.stdout)
        end = "\n".join(
            filter(None, [end, "Reason: " + runner["reason"], advice(runner["reason"])])
        )
        if way := direct(runner["reason"]):
            end += "\n\n" + way
    return f"OAMD {result['oamd']}\n\n{table(rows)}\n\n{end}"


def status(result):
    modes = {
        "benchmark": "benchmark (offline examples only)",
        "research": "research (searches arXiv and Crossref)",
    }
    rows = [
        ("Data folder", result["data"]),
        ("Mode", modes.get(result["mode"], result["mode"])),
        (
            "Qualified",
            "yes"
            if result["qualified"]
            else "no, so research cycles are disabled. See bin/oamd qualify --help",
        ),
        ("Publishing", "on, which this version refuses" if result["publish_enabled"] else "off"),
    ]
    if result.get("initialized") is False:
        return table(rows, "") + "\n\nNothing has been recorded yet."
    mail = result["mailbox"]
    rows += [
        (
            "Tasks",
            f"{mail['queued']} without an answer, {mail['active']} claimed, "
            f"{mail['replies']} answered",
        ),
        ("Articles seen", result["literature_screened"]),
        ("Proofs", f"{result['proofs_found']} found, {result['verifications']} verified"),
    ]
    from .state import STATES

    text = table(rows, "")
    jobs = [(state.replace("_", " ").lower(), result[state]) for state in STATES if state in result]
    if jobs:
        text += "\n\nInvestigations by state\n" + table(jobs)
    if result["last_events"]:
        text += "\n\nLatest events\n" + table(
            (stamp(at), state.replace("_", " ").lower(), key[:12])
            for key, state, _, at in result["last_events"]
        )
    return text


def models(result):
    solo = (
        "One queue handles every role."
        if result["mode"] == "solo"
        else "The roles use different queues."
    )
    source = {
        "default": "the default",
        "OAMD_WORKERS": "the file named in OAMD_WORKERS",
        "workers.toml": "workers.toml in the data folder",
    }[result["source"]]
    rows = [
        (
            role,
            queue,
            "any model"
            if queue not in result["models"]
            else "only " + ", ".join(result["models"][queue]),
        )
        for role, queue in result["routes"].items()
    ]
    return (
        f"{solo} The settings are {source}.\n\n"
        + table([("role", "queue", "allowed"), *rows])
        + "\n\nA queue is only a name. OAMD calls no model. docs/agents.md shows how to change this."
    )


def task(result):
    return (
        table(
            [
                ("Ticket", result["ticket"]),
                ("Job", result["job"]),
                ("Role", result["role"]),
                ("Reserved", "until " + stamp(result["expires_at"])),
            ],
            "",
        )
        + f"\n\n----- task -----\n{result['prompt'].rstrip()}\n----- end of task -----\n\n"
        f"Hand in the answer:\n  bin/oamd complete --ticket {result['ticket']} "
        "--model MODEL < answer.txt"
    )


def pending(result):
    if not result:
        return "No task is waiting for an answer."
    rows = [("role", "queue", "state", "job")]
    rows += [
        (
            row["role"],
            row["provider"],
            f"claimed, ticket {row['ticket']}, reserved until {stamp(row['expires_at'])}"
            if row["ticket"]
            else "waiting",
            row["job"],
        )
        for row in result
    ]
    return table(rows) + "\n\nTo take the next one: bin/oamd claim"


def examples(result):
    if "reproductions" not in result:
        if "waiting" in result:
            return (
                f"Investigations waiting for an answer: {result['waiting']}. "
                "To see the tasks: bin/oamd pending"
            )
        if "state" in result:
            return f"Investigation {result['job'][:12]} is now: {result['state'].replace('_', ' ').lower()}."
        return fields(result)
    lines = [f"Lean verified {result['verified']} of {result['reproductions']} known results."]
    if result["blocked"]:
        lines.append(
            f"{result['blocked']} could not be checked, because a tool was missing or was stopped. "
            "That says\nnothing about the proofs. To find out why: bin/oamd doctor"
        )
    if result["failed"]:
        lines.append(
            f"{result['failed']} failed. Read verification/build.log in the folder of each example."
        )
    if result.get("folder"):
        lines.append(f"To read them, open {result['folder']}/site/index.html")
    return "\n".join(lines)


def rehearsed(result):
    return (
        f"The offline release rehearsal succeeded for {result['records']} records.\n"
        f"The archive and the website agree on all {result['shared_files']} shared files, and a "
        "damaged PDF was rejected.\n"
        "Nothing was published. The report is build/dry-run/shadow/report.json."
    )


def qualified(result):
    controls = ", ".join(result["negative_controls"])
    return (
        f"Qualified. Lean verified {result['verified']} of {result['reproductions']} known results.\n"
        f"Every bad proof was rejected: {controls}.\n"
        f"The evidence is in {result.get('evidence', 'a temporary folder')}.\n"
        "This allows research cycles for exactly this version of the code. Publishing stays off."
    )


def study(result):
    axioms = sorted({axiom for names in result["axioms"].values() for axiom in names})
    return "\n".join(
        [
            f"Lean accepted the {result['targets']} named theorems. A fresh kernel replay agreed.",
            "Axioms used: " + (", ".join(axioms) or "none") + ".",
            f"The private page is {result['preview']}/index.html",
            "This does not show that the result is new or that the written text is right.",
        ]
    )


def draft(result):
    audit = result["audit"]
    if not result["accepted"]:
        head = "Lean rejected the draft."
    elif audit and not audit["accepted"]:
        head = "Lean accepted the draft but rejected the separate statement of its results."
    elif not result["complete"]:
        head = "Lean accepted the draft, but it is not finished or uses more than the standard axioms."
    else:
        head = "Lean accepted the draft."
    lines = [head]
    for text in (result["output"], audit["output"] if audit else ""):
        lines += ["", text] if text else []
    if result["accepted"]:
        lines += [
            "",
            "Theorems: " + (", ".join(result["theorems"]) or "none") + ".",
            "Axioms used: " + (", ".join(result["axioms"]) or "none") + ".",
        ]
    return "\n".join([*lines, "", "This is a draft, not a check. No proof was replayed."])


def queue(kind):
    def row(item):
        lines = [
            f"{item['id']}  {item.get('name', '')}  {item['state'].lower()}".replace("    ", "  ")
        ]
        digest = item.get("sha256") or item.get("study_sha256")
        lines.append(f"   study digest  {digest}")
        if item["result"]:
            page = f"{kind}/{item['result']['evidence']}/index.html"
            lines.append(f"   evidence      {page} in the data folder")
        if item["message"]:
            lines.append(f"   message       {item['message'].replace('_', ' ')}")
        if item["message"] == "not_checked":
            lines.append("   Lean could not run or finish. This says nothing about the study.")
        if item["message"] == "replay_failed":
            lines.append(
                "   To see the reason, run bin/oamd recheck-study with the same three files."
            )
        return "\n".join(lines)

    def render(result):
        if isinstance(result, list):
            return "\n".join(map(row, result)) or "The queue is empty."
        return "Nothing is waiting." if result["state"] == "IDLE" else row(result)

    return render


RENDER = {
    "doctor": doctor,
    "status": status,
    "models": models,
    "claim": task,
    "pending": pending,
    "cycle": examples,
    "benchmark": examples,
    "shadow": rehearsed,
    "qualify": qualified,
    "recheck-study": study,
    "try-lean": draft,
    "enqueue": lambda r: "The task is stored.\nTo take the next task: bin/oamd claim",
    "complete": lambda r: "The answer is recorded and the ticket is closed.",
    "recover": lambda r: "The ticket is released. The task can be claimed again.",
    "archive-lead": lambda r: "The lead is set aside, with your reason.",
    "backup": lambda r: f"The backup is in {r['backup']}",
    "empty-site": lambda r: f"The website is in {r['path']}",
    **dict.fromkeys(("study-enqueue", "study-next", "study-list"), queue("studies")),
    **dict.fromkeys(("rehearsal-enqueue", "rehearsal-next", "rehearsal-list"), queue("rehearsals")),
}


def scrub(value):
    """Apply `clean` to every text inside a result."""
    if isinstance(value, dict):
        return {key: scrub(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [scrub(item) for item in value]
    return clean(value) if isinstance(value, str) else value


def render(command, result):
    result = scrub(result)
    if isinstance(result, str):
        return paint(result, "green", sys.stdout) if result.startswith("PASS ") else result
    return RENDER.get(command, fields)(result)
