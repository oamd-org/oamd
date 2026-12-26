# Changelog

Versions follow [semantic versioning](https://semver.org). Before 1.0, any
release may change commands or file formats.

## 0.1.3 · 26 December 2026

If proofs cannot be checked in your shell, OAMD now says so before the long download
and shows another way. What a check accepts or rejects has not changed, and neither
have its limits and its sandbox.

**If you use OAMD in scripts, read this.** `doctor` and `bin/bootstrap` now end with
exit code 1 when the answer is "Not ready". It was 0. `bin/bootstrap` also stops with
exit code 1 before the download if there is no systemd user session. To install all
the same, use `bin/bootstrap --anyway`.

Changed:

- `bin/bootstrap` starts an empty job in your systemd user session before it downloads
  anything. The closed sandbox of a coding agent often has no such session, even on a
  computer that runs systemd. The message says what is missing and how to check a
  published study without OAMD.
- `recheck` and `doctor` name this cause in plain words and show the same way, `recheck`
  with the number of your study. The answer is still `NOT CHECKED`, with exit code 2.
- If `bin/bootstrap` fetched elan into the `oamd` folder, it prints the line that puts
  `lake` on your `PATH`. `scripts/replay.py` in the research repository needs it.

Documentation:

- The README begins with what OAMD is for, links to the list of results, and names two
  other ways to check a study, one of them without any account.
- Troubleshooting explains `No data available` and a missing `lake`.

The known limits of 0.1.0, listed below, still apply.

## 0.1.2 · 25 December 2026

An unfinished installation of Mathlib no longer makes a sound study look wrong. On a
complete installation, every check gives the same answer as before.

Fixed:

- If the installation of Mathlib was interrupted, `recheck` could answer `FAIL`
  for a study with nothing wrong in it. It now answers `NOT CHECKED`, names a
  missing part and says to run `bin/bootstrap` again. The other commands that check
  a study or a draft do the same.
- `doctor` said "Ready" in this case. It now looks for missing and empty files of
  Mathlib. That takes less than a second on our desktop.
- Running `bin/bootstrap` again now repairs such an installation. In 0.1.1 it could
  leave a file missing.

Documentation:

- The README and its picture said that Lean checks every step of a study. They now
  say that it checks the main results. Each study lists what Lean does not check.
- The tutorial compares study 10 with the current value on the website, so it stays
  right when the study is corrected.

The known limits of 0.1.0, listed below, still apply.

## 0.1.1 · 25 December 2026

Easier to install, run and understand. What a check accepts or rejects has not
changed, and neither have the limits on time and memory.

**If you use OAMD in scripts, read this.** Commands now print text for people.
Add `--json` to get the JSON that 0.1.0 printed.

Command line:

- `bin/oamd` without arguments shows the main commands. `--help` lists all of
  them in groups, and `COMMAND --help` shows the options of one command with an
  example. `--version` is new.
- `bin/oamd recheck FOLDER` is a shorter spelling of
  `bin/oamd recheck-edition --record FOLDER`, which still works.
- `bin/oamd try-lean FILE` is new. It compiles a draft in the sandbox and prints
  everything Lean says. It is a writing aid, not a check.
- `--json` works with every command. For `recheck` it gives the verdict, also
  when the answer is `FAIL` or `NOT CHECKED`.
- Errors no longer show internal names such as `BudgetError`, and most say what to
  do next. `doctor` explains why the sandbox cannot start, for example inside a
  coding agent's own sandbox.
- Long checks show the time since the start, and a running clock in a terminal.
- Paths are relative to the folder you are in. In 0.1.0 they were relative to the
  `oamd` folder, wherever you were.
- Control characters in a study's title or in a task can no longer change what
  the terminal shows.
- An option that a command does not use is now an error. Leaving out a required
  option always ends with exit code 2. For `correct`, `retract`,
  `retry-delivery` and `archive-lead` it was 1.
- `doctor --json` also gives the OAMD version. `benchmark` and `cycle` also give
  the folder of their results.

Fixed:

- A stored study is no longer marked as failed when Lean could not run or finish.
  `study-next` and `rehearsal-next` keep it in the queue behind studies not yet
  tried, do not count the attempt, and end with exit code 2.
- `recheck-study` and `rehearse-study` say `NOT CHECKED` instead of failing the
  study when the sandbox cannot start.
- `rehearse-study` gives the reason when it fails. In 0.1.0 it told you to check
  job logs that do not exist.

Installation:

- `bin/bootstrap` names every missing program at once before it downloads
  anything, warns if systemd is not running, and shows its four steps.
- curl is now listed as a requirement. It always was one.

Documentation:

- New: a tutorial, a page on Claude Code, Codex and other agents, a
  troubleshooting page, a glossary, an index, and pictures in light and dark.
- The README has two clear paths, recheck a study or start your own research.
- The README and the pages on checking say plainly that a check also passes when
  the Lean theorem and its restatement are both weaker than the text.
- The scientific protocol describes what the pipeline does today. Internal plans
  were removed from it. `CONTRIBUTING.md` is now written for people, and
  `START.md` and `AGENTS.md` say that they are for agents.
- Tests check the links, the commands in the examples, the version numbers and
  the pictures.

Project:

- Added a citation file, a code of conduct, a security policy, issue and pull
  request forms, and a GitHub workflow that runs the linter and the tests that
  need no Lean.

The known limits of 0.1.0, listed below, still apply.

## 0.1.0 · 25 December 2026

First public release.

What you can do with it:

- Recheck a published OAMD study with `bin/oamd recheck-edition`. It checks
  the files, compiles the proofs, traces every theorem to its axioms and
  replays the proofs in a fresh Lean kernel, in a sandbox without network
  access.
- Check your own single-module Lean study with `bin/oamd recheck-study`, or
  queue several with the `study-` commands.
- Build and check five known results with `bin/oamd cycle --dry-run`.
- Run the pipeline for three-variable polynomial inequalities with your own
  AI agent supplying the answers through a local task mailbox.

Known limits:

- Tested only on Ubuntu 26.04, x86-64. The proof checks need systemd and
  Bubblewrap.
- There is no publishing command. The code for it is present and tested
  offline, but nothing in the command line uses it.
- Studies are pinned to Lean 4.37.0 and one Mathlib revision. A study made
  with other versions is rejected.
- Each step of a proof check is stopped after one hour. A check that is
  stopped is reported as not checked, never as a failed proof.
