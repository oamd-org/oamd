# OAMD · Open Autonomous Mathematical Discovery

OAMD helps you do mathematical research with your own AI coding agent and
check the results with [Lean](https://lean-lang.org), a program that verifies
formal proofs. Your agent does the thinking. OAMD gives it a method to
follow, a record of the work and a sandbox that rechecks every proof.

It is for people who already use a coding agent such as Claude Code or Codex
and want to study a mathematical question, and for anyone who wants to
recheck a published OAMD result on their own computer. Rechecking needs no
AI account.

This is version 0.1.0, an early release. Expect rough edges.

**What works today**

- Rechecking a released OAMD study. One command confirms the files are
  unaltered and runs its Lean proofs again.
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
Bubblewrap (`sudo apt install bubblewrap` on Ubuntu).

```sh
git clone https://github.com/oamd-org/oamd.git
cd oamd
uv sync --locked
bin/bootstrap
bin/oamd doctor
```

`bin/bootstrap` installs the pinned Lean version and the parts of the
Mathlib library that the examples and released studies use. It needs no
administrator rights. It downloads about 1 GB and uses about 7 GB of disk.
It uses [elan](https://github.com/leanprover/elan), the Lean installer, if
you have it. Otherwise it fetches Ubuntu's `elan` package into this folder.
If that package is missing on your system, install elan first.

In the `doctor` output, look for `"ready": true` under `proof_runner`. If it
is false, the `reason` line says what to fix. Common causes are a skipped
`bin/bootstrap`, a container or remote shell without a systemd user session,
and a system policy that blocks Bubblewrap. Each check can use 3 GB of memory.

## Recheck a released study

Released studies are listed at [oamd-org.github.io](https://oamd-org.github.io/)
and stored in [oamd-org/research](https://github.com/oamd-org/research).
Pick a study and note two values from the
[catalogue file](https://oamd-org.github.io/catalogue.json): its `id` and its
`sha256`. The `sha256` is the fingerprint of the exact files you should get.
From the `oamd` folder, fetch the study by its version tag and check it. Fill
in the values for your study. If the catalogue gives a `version` above 1, use
that number in the tag.

```sh
ID=OAMD-YYYY-NNNN
EXPECTED=the-sha256-value-from-the-catalogue
git clone --branch "$ID-v1" https://github.com/oamd-org/research.git ../oamd-research
bin/oamd recheck-edition \
  --record "$(realpath ../oamd-research)/research/$ID" \
  --manifest-sha256 "$EXPECTED"
```

@@TIMING@@ A pass prints the study's
main theorem names and `"replay": true`. Any changed, missing or extra file
stops the check, and the message names the problem. Take the fingerprint from
the website, never from the downloaded folder, or an altered copy could vouch
for itself. The [edition guide](docs/editions.md#repeat-the-formal-checks-on-a-received-edition)
explains what the check covers.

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

@@DRYRUN@@ Then open `build/dry-run/site/index.html`. A result shown as
`blocked` means a tool was missing and the proof was not checked.

## More

| Page | What it covers |
|---|---|
| [START.md](START.md) | Instructions for your AI agent |
| [Scientific protocol](docs/methodology.md) | What counts as evidence, and the limits of each check |
| [Pipeline operation](docs/pipeline.md) | Task mailbox, qualification and rehearsal commands |
| [Study replays](docs/studies.md) | Checking your own Lean study outside the pipeline |
| [Contributing](CONTRIBUTING.md) | Reporting a problem or proposing a change |
| [Changelog](CHANGELOG.md) | What is in each version |

OAMD is available under the [Apache License 2.0](LICENSE). Studies in the
research repository carry their own licence files.
