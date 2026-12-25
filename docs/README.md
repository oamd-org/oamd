# Documentation

## Start here

| Page | Read it to |
|:--|:--|
| [Tutorial](tutorial.md) | recheck a published study and try to cheat the checker, in about ten minutes |
| [Using your coding agent](coding-agents.md) | set up Claude Code, Codex or another agent |
| [Troubleshooting](troubleshooting.md) | understand an error message |
| [Glossary](glossary.md) | look up a word |

## Check proofs

| Page | Read it to |
|:--|:--|
| [Recheck a published study](recheck.md) | see what the check covers and what its answers mean |
| [Study replays](studies.md) | check your own Lean study outside the pipeline |
| [A worked reproduction](first-result.md) | follow one small known result from statement to checked proof |

## Run research

| Page | Read it to |
|:--|:--|
| [START.md](../START.md) | see the instructions your AI agent follows |
| [Agents, reviews and handover](agents.md) | split the work between sessions or accounts |
| [Scientific protocol](methodology.md) | see what counts as evidence, and the limits of each check |
| [The built-in pipeline](pipeline.md) | use the task mailbox, qualification and rehearsal commands |

## Internals

These pages describe code that prepares releases. This version cannot publish.

| Page | Read it to |
|:--|:--|
| [Archive and website delivery](delivery.md) | understand the release transport, tested offline only |
| [Reviewed editions](editions.md) | understand the earlier package format |

## Where things are

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/places-dark.svg">
  <img src="images/places-light.svg" width="960" alt="A map. On your computer, your coding agent works in the oamd folder and may send what it reads to its provider. The oamd command passes proofs to a sandbox without network access and keeps a private record in the data folder. Published studies come from GitHub. Search terms go to arXiv and Crossref only if you turn that on.">
</picture>

| Place | What it holds |
|:--|:--|
| `bin/` | `bin/bootstrap` installs, `bin/oamd` does everything else |
| `oamd/` | the Python code behind the commands |
| `lean/` | the fixed versions of Lean and Mathlib, and Mathlib itself after the installation |
| `configuration/` | the pipeline's mode and its search topics |
| `build/` | pages and evidence made on your computer. Safe to delete |
| `~/data/oamd` | your private record. Set `OAMD_DATA` to keep it somewhere else |

The record is private in the sense that OAMD never uploads it. Your coding agent
sends what it reads to its own provider.

The pictures are drawn by [images/make.py](images/make.py). The terminal picture
is made from [the saved output of a real run](images/session.txt).
