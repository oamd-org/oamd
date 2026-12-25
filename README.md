# OAMD · Open Autonomous Mathematical Discovery

OAMD helps you do mathematical research with your own AI coding agent and
check the results with [Lean](https://lean-lang.org), a program that verifies
formal proofs. Your agent does the thinking. OAMD gives it a method to
follow, a record of the work and a sandbox that rechecks every proof.

It is for people who already use a coding agent such as Claude Code or Codex
and want to study a mathematical question, and for anyone who wants to
recheck a published OAMD study on their own computer. Rechecking needs no
AI account.

This is version 0.1.0, an early release. Expect rough edges.

**What works today**

- Rechecking a published OAMD study. One command confirms that its files are
  intact and runs its Lean proofs again.
- Five worked examples of known results, from statement to checked proof.
- One research pipeline for a narrow family: polynomial inequalities in three
  variables that can be proved by writing a difference as a sum of squares.
- Written instructions your agent can follow to run a study of its own.

**What does not**

- OAMD does not find theorems by itself. It never calls an AI model. It
  stores questions and answers, and your agent supplies the answers.
- The pipeline cannot handle mathematics outside that narrow family. Broader
  studies are done by you and your agent, then checked with the replay tools.
- There is no publishing command, so OAMD never puts your work online. Your
  AI agent still sends what it reads to its own provider, and the research
  pipeline sends search terms to arXiv and Crossref once you turn it on.
- A passed check means Lean accepted the stated theorem. It does not mean the
  result is new, important or reviewed by a person.
- It has been tested only on Ubuntu 26.04 on an x86-64 machine. The proof
  checks need Linux with systemd, so macOS and Windows are not supported.

## Install

You need Git, Python 3.12 or later, [uv](https://docs.astral.sh/uv/) and
Bubblewrap (`sudo apt install bubblewrap` on Ubuntu). Then:

```sh
git clone https://github.com/oamd-org/oamd.git
cd oamd
bin/bootstrap
```

This installs the pinned versions of Lean and its mathematics library,
Mathlib. It needs no administrator rights, downloads about 1.2 GB and uses
about 12 GB of disk. It uses [elan](https://github.com/leanprover/elan), the
Lean installer, if you have it. Otherwise it fetches Ubuntu's `elan` package
into this folder. If your system has no such package, install elan first.

It finishes with a self-test, which you can repeat with `bin/oamd doctor`.
Look for `"ready": true` under `proof_runner`. If it is false, the `reason`
line says why. Common causes are a container or remote shell without a systemd
user session, and a system policy that blocks Bubblewrap. A proof check can
use about 3 GB of memory.

## Recheck a published study

Published studies are listed at [oamd-org.github.io](https://oamd-org.github.io/).
From the `oamd` folder, fetch them all and check one:

```sh
git clone https://github.com/oamd-org/research.git ../oamd-research
bin/oamd recheck-edition --record ../oamd-research/research/OAMD-2026-0003
```

The answer is `PASS`, `FAIL` with the reason, or `NOT CHECKED` if Lean could
not run or finish. This study takes about two minutes on our desktop. Longer
ones can take ten or more.
[What the check covers](docs/recheck.md) explains each step and how to confirm
that your copy matches the website.

## Start your own research

Open the `oamd` folder in your coding agent and tell it what you want to
study. For example:

> Act as my principal investigator. Set up OAMD using this account, verify
> the examples and investigate a small problem in mathematical optimisation.
> Keep the work private and tell me what you established.

The agent follows [START.md](START.md). One AI account is enough. A proof
should also be reviewed in a separate session that has not seen the author's
reasoning. If your agent cannot do that, the result stays marked as awaiting
review. You can [add a second agent](docs/agents.md) later.

To see a complete small example first, read the
[worked reproduction](docs/first-result.md), or build all five examples:

```sh
bin/oamd cycle --dry-run
```

This takes several minutes. Then open `build/dry-run/site/index.html`. A
result shown as `blocked` means a tool was missing or was stopped, and the
proof was not checked.

## More

| Page | What it covers |
|---|---|
| [START.md](START.md) | Instructions for your AI agent |
| [Recheck a published study](docs/recheck.md) | What the check covers and what its answers mean |
| [Scientific protocol](docs/methodology.md) | What counts as evidence, and the limits of each check |
| [Pipeline operation](docs/pipeline.md) | Task mailbox, qualification and rehearsal commands |
| [Study replays](docs/studies.md) | Checking your own Lean study outside the pipeline |
| [Contributing](CONTRIBUTING.md) | Reporting a problem or proposing a change |
| [Changelog](CHANGELOG.md) | What is in each version |

OAMD is available under the [Apache License 2.0](LICENSE). Studies in the
research repository carry their own licence files.
