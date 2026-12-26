# Using your coding agent

OAMD contains no AI. You open its folder in a coding agent, and the agent reads
the instructions, runs the commands and does the mathematics. Any agent works if
it can read files and run commands in a Linux terminal.

Install OAMD first ([README](../README.md#quick-start)). `bin/oamd doctor` should
say **Ready** in your own terminal.

## Start

| Agent | Start it in the `oamd` folder | Instructions it reads by itself |
|:--|:--|:--|
| Claude Code | `claude --add-dir ~/data/oamd` | `CLAUDE.md`, which points to `AGENTS.md` |
| Codex | `codex --add-dir ~/data/oamd` | `AGENTS.md` |
| Another agent | see its own manual | often `AGENTS.md`. If unsure, begin with "Read AGENTS.md and START.md" |

`~/data/oamd` is where OAMD keeps its record. Create it first with
`mkdir -p ~/data/oamd`. The option lets the agent write there, because agents
usually may write only inside the folder they were started in.

Then say what you want. A good first request is small and has a known answer:

> Read START.md. Reproduce BENCH-01, explain its assumptions, and show me the
> log of the Lean check. Keep everything local.

For research, name the topic and the limits:

> Act as my principal investigator. Investigate a small problem in graph theory.
> Keep the work private. Tell me what you established, what failed, and what
> nobody has reviewed yet.

## Get a separate AI review

A session that wrote a proof is a poor judge of it. Ask for the review in a new
session, and give it only the claim, the definitions, the proof and the sources:

1. In the first session: "Write the claim, the proof and the references to a
   file for a reviewer. Leave out your opinion of them."
2. Start a new session in the same folder. In Claude Code and Codex a plain
   `claude` or `codex` starts one.
3. In the new session: "You are an independent reviewer. Read the claim and write
   its statement in Lean yourself, before you open the proof. Then compare. Look
   for a missing assumption, an endpoint case that fails and an earlier
   publication of the same result."

The order in step 3 matters. If the Lean theorem is weaker than the text, a
reviewer who copies it will repeat the mistake, and every check of OAMD passes.

A review by the same model can share the author's blind spots. A second model or
a second account helps, but it is still AI review, not human review.
[Agents, reviews and handover](agents.md) shows how to route work between them.

## When the agent's own sandbox gets in the way

Many agents run commands in a sandbox. OAMD runs every proof in a sandbox of its
own, and one usually cannot start inside the other. Then `bin/oamd doctor` says
**Ready** in your terminal but **Not ready** when the agent runs it, and
`bin/bootstrap` stops there before the download. For example:

```text
Not ready. Proofs cannot be checked here yet.
Reason: There is no usable systemd user session. Failed to connect to user scope bus via local transport: Operation not permitted
```

We see this in Codex 0.179 when it may write only inside the project. There are
two ways to handle it:

- When the agent asks to run a `bin/oamd` command outside its sandbox, read the
  command and allow it. The proof is still checked in OAMD's own sandbox.
- Or run `bin/bootstrap` and the proof checks yourself and let the agent read the
  result.

If neither is possible, a published study can still be checked
[without OAMD's sandbox](troubleshooting.md#no-systemd-user-session).

There is no need to turn off the agent's sandbox for everything else, and we
advise against it.

## Let the agent test its drafts

Proofs rarely compile the first time. This command compiles a draft in OAMD's
sandbox and prints everything Lean says:

```sh
bin/oamd try-lean Main.lean
bin/oamd try-lean Main.lean --audit Audit.lean
```

It helps with writing and is not evidence. For a real check of a study, see
[Study replays](studies.md).

## Let the agent read exact results

Every command prints text for people. With `--json` it prints the full result as
JSON, which suits agents and scripts. The exit code of `doctor` is 0 for **Ready**
and 1 for **Not ready**:

```sh
bin/oamd doctor --json
bin/oamd recheck ../oamd-research/research/OAMD-2026-0003 --json
```

## What leaves your computer

OAMD uploads nothing. Your agent sends what it reads to its own provider, under
your agreement with that provider. The research pipeline sends search terms to
arXiv and Crossref once you turn it on. Keep passwords, keys and confidential
documents out of the folder.
