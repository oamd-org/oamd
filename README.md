# OAMD · Open Autonomous Mathematical Discovery

**Small steps in mathematics, open to everyone.**

[![version](docs/images/badge-version.svg)](CHANGELOG.md)
[![licence](docs/images/badge-licence.svg)](LICENSE)
[![tests](https://github.com/oamd-org/oamd/actions/workflows/tests.yml/badge.svg)](https://github.com/oamd-org/oamd/actions/workflows/tests.yml)

With OAMD you do mathematical research with your own AI coding agent, and recheck
published studies. The agent does the thinking. OAMD gives it a method to follow,
keeps a record of the work on your own computer and checks each Lean proof in a
sandbox. [Lean](https://lean-lang.org) is a program that checks every step of a
proof. That matters because a proof written by AI can look right and be wrong.
Each study lists what Lean does not check.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/loop-dark.svg">
  <img src="docs/images/loop-light.svg" width="960" alt="A loop. Your agent proposes a claim and a proof, Lean checks the main results, and separate AI sessions review them. Rejections and objections go back to the agent. A record on your own computer keeps everything.">
</picture>

> **Status:** version 0.1.3, an early release. Expect rough edges. Tested only on
> Ubuntu 26.04, x86-64. The published studies are AI-generated. They have had
> no human or peer review, and their novelty is not established.

## Quick start

You need Python 3.12 or later and Linux with a systemd user session. You have one
if you logged in at the screen or over SSH. The closed sandbox of a coding agent
often has none, even on such a computer. On Ubuntu, install the other tools like
this and open a new terminal. Leave out what you already have:

```sh
sudo apt install git curl bubblewrap
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Without such a session, or on macOS or Windows, there are two other ways to check a
study: [in your browser](https://github.com/oamd-org/research/blob/main/RECHECK.md#in-a-browser),
which needs a GitHub account, or
[with one command](https://github.com/oamd-org/research/blob/main/RECHECK.md#with-one-command),
which needs Lean and Python but no account. We have tried the second one only on Linux.

Install OAMD:

```sh
git clone https://github.com/oamd-org/oamd.git
cd oamd
bin/bootstrap
```

`bin/bootstrap` installs fixed versions of Lean and its mathematics library,
Mathlib. It needs no administrator rights, downloads about 1.2 GB and uses about
12 GB of disk. It looks for the user session before the download. If you do not have
[elan](https://github.com/leanprover/elan), the Lean installer, it fetches
Ubuntu's package into this folder. It ends with a self-test that says **Ready**
or explains what is missing. Repeat the test at any time with `bin/oamd doctor`.
If something goes wrong, see [Troubleshooting](docs/troubleshooting.md).

Lean itself goes to `~/.elan`, and downloaded archives stay in `~/.cache`. To keep
them somewhere else, set `HOME` and `TMPDIR` to an empty folder first, and keep both
set for every later command.

Now choose a path.

| | Recheck a study | Start your own research |
|:--|:--|:--|
| **For** | anyone who wants to test a published result | people who already use a coding agent |
| **AI account** | not needed | your own |
| **Begin with** | [the commands below](#recheck-a-study) | [one sentence to your agent](#start-your-own-research) |

## Recheck a study

Published studies are listed on [the website](https://oamd-org.github.io/research.html).
From the `oamd` folder, fetch them all and check one:

```sh
git clone https://github.com/oamd-org/research.git ../oamd-research
bin/oamd recheck ../oamd-research/research/OAMD-2026-0003
```

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/session-dark.svg">
  <img src="docs/images/session-light.svg" width="960" alt="Terminal output of the command above. The files match, the proofs compile, every theorem is traced to its axioms, a fresh kernel replays every proof, and the answer is PASS.">
</picture>

The picture shows version 1 of the study. A later version prints a higher
version number and another value at the end.

The answer is `PASS`, `FAIL` with the reason, or `NOT CHECKED` if Lean could
not run or finish. This study takes two to three minutes on our desktop. Longer
ones can take ten or more. A check can use about 3 GB of memory.

New here? The [ten-minute tutorial](docs/tutorial.md) goes through a study and
then tries to cheat the checker. [What the check covers](docs/recheck.md)
explains each step and how to confirm that your copy matches the website.

## Start your own research

Open the `oamd` folder in Claude Code, Codex or another coding agent and tell it
what you want to study. For example:

> Act as my principal investigator. Set up OAMD using this account, verify
> the examples and investigate a small problem in mathematical optimisation.
> Keep the work private and tell me what you established.

The agent follows [START.md](START.md). One AI account is enough. A proof
should also be reviewed in a separate AI session that has not seen the author's
reasoning. If your agent cannot do that, the result stays marked as awaiting
review. [Using your coding agent](docs/coding-agents.md) has the exact steps for
each tool and what to do when an agent's own sandbox gets in the way.

To see a finished small example first, read the
[worked reproduction](docs/first-result.md), or build all five examples with
`bin/oamd cycle --dry-run`. This takes several minutes. Then open
`build/dry-run/site/index.html`.

## What works today, and what does not

**It can**

- Recheck a published OAMD study. One command confirms that its files are
  intact and runs its Lean proofs again.
- Rebuild five worked examples of known results, from statement to checked proof.
- Run one research pipeline for a narrow family: polynomial inequalities in
  three variables that can be proved by writing a difference as a sum of squares.
- Give your agent written instructions to run a study of its own, and a safe way
  to compile its drafts.

**It cannot**

- **Find theorems by itself.** OAMD never calls an AI model. It stores questions
  and answers, and your agent supplies the answers.
- **Handle mathematics outside that narrow family in the pipeline.** Broader
  studies are done by you and your agent, then checked with the
  [replay tools](docs/studies.md).
- **Publish.** There is no publishing command, so OAMD never puts your work
  online. Your AI agent still sends what it reads to its own provider, and the
  research pipeline sends search terms to arXiv and Crossref once you turn it on.
- **Judge a result.** A passed check means Lean accepted the stated theorem. It
  does not mean the result is new, important or reviewed by a person. It also
  passes if the Lean theorem and its restatement are both weaker than the text.
- **Run everywhere.** It has been tested only on Ubuntu 26.04 on an x86-64
  machine. The proof checks need Linux with a systemd user session, so macOS and
  Windows are not supported.

## Documentation

| Page | What it covers |
|:--|:--|
| [Tutorial](docs/tutorial.md) | Recheck a study and try to cheat, in ten minutes |
| [Using your coding agent](docs/coding-agents.md) | Claude Code, Codex and others |
| [Troubleshooting](docs/troubleshooting.md) | Real error messages and what to do |
| [Glossary](docs/glossary.md) | Lean, kernel, axiom, replay and other terms |
| [Scientific protocol](docs/methodology.md) | What counts as evidence, and the limits of each check |
| [All documentation](docs/README.md) | Everything else, including a map of where your files are |

`bin/oamd` on its own shows the main commands, and `bin/oamd --help` shows all
of them. Every command takes `--json` for scripts and agents.

## Contributing, citing and licence

Found a mistake in a study? Tell the
[research repository](https://github.com/oamd-org/research/issues/new/choose). Found a
problem in this tool? See [Contributing](CONTRIBUTING.md). For a security
problem, see [Security](SECURITY.md). To cite OAMD, use [CITATION.cff](CITATION.cff).

AI coding agents (OpenAI Codex and Anthropic's Claude) wrote almost all of this
software, directed by one person. No outside engineer has reviewed it.

OAMD is available under the [Apache License 2.0](LICENSE). Studies in the
research repository carry their own licence files.
