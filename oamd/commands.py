"""The command line: what each command does, the options it takes and an example of it."""

import argparse
import difflib
import os
from pathlib import Path

from . import __version__

STUDY = "../oamd-research/research/OAMD-2026-0003"
OVERVIEW = f"""\
OAMD {__version__} · mathematical research with your own AI agent, checked in Lean

Check a published study
  bin/oamd doctor             see whether proofs can be checked on this computer
  bin/oamd recheck FOLDER     run the Lean proofs of a published study again

See complete small examples
  bin/oamd cycle --dry-run    rebuild and check five known results

Do your own research
  Open this folder in your coding agent and say what you want to study.
  The agent reads START.md and runs the other commands for you.
  bin/oamd try-lean FILE      compile a draft of a proof in the sandbox
  bin/oamd status             see what has been recorded so far

All commands   bin/oamd --help
One command    bin/oamd recheck --help
Documentation  docs/README.md
"""


def here(value):
    """Read a path relative to the folder the user is in. bin/oamd itself moves to the root."""
    return Path(os.getenv("OAMD_CWD", "")) / Path(value).expanduser()


FILE = dict(type=here, metavar="FILE")
OPTIONS = {
    "--manifest-sha256": dict(metavar="DIGEST", help="also compare with this value, copied from "
                              "the study's sha256sums entry on the website"),
    "--dry-run": dict(action="store_true", help="only rebuild the five known results, offline, "
                      "and write a preview site to build/dry-run"),
    "--plan": dict(FILE, help="the JSON plan or list of saved digests"),
    "--archive": dict(FILE, help="the study as a ZIP file"),
    "--audit": dict(FILE, help="the separate Lean file that restates the main results"),
    "--expanded": dict(FILE, help="the second, expanded statement check"),
    "--correspondence": dict(FILE, help="the reviewer's notes, a text file"),
    "--seal": dict(FILE, help="the reviewer's sealed decision, a JSON file"),
    "--seal-sha256": dict(metavar="DIGEST", help="the digest of the seal, kept separately"),
    "--study-sha256": dict(metavar="DIGEST", help="which queued study to use, from study-list"),
    "--id": dict(metavar="STUDY", help="the study number"),
    "--reason": dict(metavar="TEXT", help="why, in one or two sentences"),
    "--job": dict(metavar="NAME", help="the investigation this belongs to"),
    "--role": dict(choices=("screen", "derive", "review", "code"), help="the kind of work"),
    "--provider": dict(metavar="QUEUE", help="which queue to take from, if there are several"),
    "--ticket": dict(metavar="TICKET", help="the ticket that `claim` printed"),
    "--model": dict(metavar="NAME", help="the model that wrote the answer"),
    "--input-tokens": dict(type=int, metavar="N", help="tokens read, if known"),
    "--output-tokens": dict(type=int, metavar="N", help="tokens written, if known"),
}
SEALED = "--expanded --correspondence --seal --seal-sha256"
# Each row: name, one-line help, required options, other options, example, further explanation.
GROUPS = {
    "Check proofs": [
        ("doctor", "see whether proofs can be checked on this computer", "", "", "",
         "Starts the pinned Lean inside the real sandbox and looks for missing files of Mathlib.\n"
         "Installs and changes nothing. The exit code is 0 for Ready and 1 for Not ready."),
        ("recheck", "run the Lean proofs of a published study again", "", "--manifest-sha256",
         STUDY,
         "The answer is PASS (exit code 0), FAIL with the reason (1), or NOT CHECKED if Lean\n"
         "could not run or finish (2). docs/recheck.md explains each step. The earlier\n"
         "spelling, recheck-edition --record FOLDER, still works."),
        ("try-lean", "compile a draft of a proof in the sandbox", "", "--audit", "Main.lean",
         "Prints everything Lean says, the theorems and the axioms they use. This helps you to\n"
         "write a proof. It replays nothing and is not evidence. The exit code is 0 if nothing\n"
         "is missing, 1 if Lean rejects something or a proof is unfinished, 2 if Lean could\n"
         "not run."),
        ("recheck-study", "check your own single-file Lean study", "--plan --archive --audit", "",
         "--plan plan.json --archive study.zip --audit Audit.lean",
         "docs/studies.md says what the three files must contain."),
    ],
    "Worked examples and the built-in pipeline": [
        ("cycle", "advance the pipeline by one step", "", "--dry-run", "--dry-run",
         "With --dry-run this is a safe first example. It takes several minutes. Without it,\n"
         "the command follows the mode in configuration/operation.toml. See docs/pipeline.md."),
        ("benchmark", "rebuild the five known results in build/benchmark", "", "", "", ""),
        ("shadow", "rehearse a release of the dry run, offline", "", "", "",
         "Run `bin/oamd cycle --dry-run` first."),
        ("qualify", "test this installation thoroughly before research", "", "", "",
         "Runs the unit tests, the five examples, four proofs that must be rejected and a\n"
         "release rehearsal. Research cycles stay disabled until it succeeds."),
        ("status", "see what has been recorded so far", "", "", "", ""),
        ("backup", "copy the database and the evidence", "", "", "", ""),
    ],
    "Tasks for your AI agent": [
        ("models", "see which queue handles each role", "", "", "", ""),
        ("enqueue", "add a task, read from standard input", "--job --role", "",
         "--job MY-1 --role review < question.txt", ""),
        ("pending", "list the tasks that have no answer yet", "", "", "", ""),
        ("claim", "take the next task and print it", "", "--provider", "", ""),
        ("complete", "hand in an answer, read from standard input", "--ticket --model",
         "--input-tokens --output-tokens", "--ticket TICKET --model MODEL < answer.txt", ""),
        ("recover", "release a ticket whose time has run out", "--ticket", "",
         "--ticket TICKET", ""),
        ("archive-lead", "set aside a lead that is not worth studying", "--job --reason", "",
         '--job JOB --reason "Theorem 2 of the source already settles it"', ""),
    ],
    "Queues for your own studies (docs/studies.md)": [
        ("study-enqueue", "store a study to be checked later", "--plan --archive --audit", "",
         "--plan plan.json --archive study.zip --audit Audit.lean", ""),
        ("study-next", "check the next stored study", "", "", "", ""),
        ("study-list", "list the stored studies and their results", "", "", "", ""),
        ("rehearse-study", "rehearse the release of one reviewed study",
         "--plan --archive --audit " + SEALED, "", "", ""),
        ("rehearsal-enqueue", "store a rehearsal for a checked study",
         "--study-sha256 " + SEALED, "", "", ""),
        ("rehearsal-next", "run the next stored rehearsal", "", "", "", ""),
        ("rehearsal-list", "list the stored rehearsals", "", "", "", ""),
        ("rehearsal-catalogue", "rebuild a private collection from saved digests", "--plan", "",
         "--plan pins.json", ""),
        ("rehearsal-inventory", "check the proof files of saved rehearsals", "--plan", "",
         "--plan pins.json", ""),
    ],
    "Release records (this version cannot publish)": [
        ("empty-site", "build a website with no studies", "", "", "", ""),
        ("retry-delivery", "allow an interrupted release to be tried again", "--id", "", "", ""),
        ("correct", "queue a correction notice", "--id --reason", "", "", ""),
        ("retract", "queue a retraction notice", "--id --reason", "", "", ""),
    ],
}
COMMANDS = {row[0]: row[1:] for rows in GROUPS.values() for row in rows}


class Parser(argparse.ArgumentParser):
    def error(self, message):
        name = self.prog.removeprefix("bin/oamd").strip()
        lines = [f"{self.prog}: {message}"]
        if name and COMMANDS[name][3]:
            lines.append(f"Example: {self.prog} {COMMANDS[name][3]}")
        lines.append(f"Help:    {self.prog} --help")
        self.exit(2, "\n".join(lines) + "\n")


def listing():
    width = max(map(len, COMMANDS)) + 2
    return "\n\n".join(title + "\n" + "\n".join(f"  {row[0]:<{width}}{row[1]}" for row in rows)
                       for title, rows in GROUPS.items())


def parser():
    raw = argparse.RawDescriptionHelpFormatter
    top = Parser(prog="bin/oamd", usage="bin/oamd COMMAND [options]", formatter_class=raw,
                 add_help=False, description=listing(),
                 epilog="Example: bin/oamd recheck " + STUDY + "\n"
                        "For one command: bin/oamd recheck --help")
    flags = top.add_argument_group("Options for every command")
    flags.add_argument("-h", "--help", action="help", help="show this help")
    flags.add_argument("--json", action="store_true", help="print the full result as JSON")
    flags.add_argument("--version", action="version", version=f"OAMD {__version__}")
    top.set_defaults(record=None, **{name.lstrip("-").replace("-", "_"):
                                     False if name == "--dry-run" else None for name in OPTIONS})
    commands = top.add_subparsers(dest="command", help=argparse.SUPPRESS)
    for name, (text, required, optional, example, more) in COMMANDS.items():
        end = f"Example:\n  bin/oamd {name} {example}".rstrip()
        sub = commands.add_parser(name, prog="bin/oamd " + name, epilog=end, formatter_class=raw,
                                  aliases=["recheck-edition"] if name == "recheck" else [],
                                  description=text[0].upper() + text[1:] + "."
                                  + ("\n\n" + more if more else ""))
        if name == "recheck":
            sub.add_argument("folder", nargs="?", type=here, metavar="FOLDER",
                             help="the folder of one study")
            sub.add_argument("--record", type=here, help=argparse.SUPPRESS)
        if name == "try-lean":
            sub.add_argument("file", type=here, metavar="FILE", help="the Lean file")
        for option in required.split():
            sub.add_argument(option, required=True, **OPTIONS[option])
        for option in optional.split():
            sub.add_argument(option, **OPTIONS[option])
        sub.add_argument("--json", action="store_true", default=argparse.SUPPRESS,
                         help="print the full result as JSON")
    return top


def fail(command, message):
    """Report a mistake in how a command was called. The exit code is 2."""
    Parser(prog="bin/oamd " + command).error(message)


def parse(words):
    top = parser()
    name = next((word for word in words if not word.startswith("-")), None)
    if name and name not in COMMANDS and name != "recheck-edition":
        close = difflib.get_close_matches(name, COMMANDS, 1)
        top.error(f"there is no command {name!r}."
                  + (f" Did you mean {close[0]!r}?" if close else ""))
    args = top.parse_args(words)
    if args.command == "recheck-edition":
        args.command = "recheck"
    if args.command == "recheck":
        if (args.folder is None) == (args.record is None):
            fail("recheck", "name one study folder")
        args.record = args.folder or args.record
    return args
