# Recheck a published study

New here? The [tutorial](tutorial.md) does this step by step.

```sh
git clone https://github.com/oamd-org/research.git ../oamd-research
bin/oamd recheck ../oamd-research/research/OAMD-2026-0003
```

Run this from the `oamd` folder after `bin/bootstrap`. No AI account is needed.
It needs a systemd user session. Without one, see
[another way to check a study](troubleshooting.md#no-systemd-user-session).

## What it checks

1. Every file matches `SHA256SUMS`, with nothing missing or added.
2. `lean/Main.lean` and `lean/Audit.lean` are the files that
   `verification/report.json` says were checked, and the study uses the same
   Lean and Mathlib versions as this copy of OAMD.
3. `Main.lean` compiles.
4. `Audit.lean` compiles. It states the main results a second time, so you can
   read what was proved without reading the proofs.
5. Every theorem in `Main.lean` rests only on Lean's three standard axioms:
   `propext`, `Classical.choice` and `Quot.sound`. An unfinished proof or an
   added assumption shows up here.
6. A separate Lean program, `leanchecker`, checks every proof again from
   scratch, Mathlib's included. This is the slow step.

Steps 3 to 6 run in a sandbox with no network and no access to your files.

## What the answer means

| Output | Exit code | Meaning |
|:--|:--|:--|
| `PASS` | 0 | All six checks succeeded |
| `FAIL` | 1 | Something in the study does not match or does not check. The reason follows. A wrong path is also reported here |
| `NOT CHECKED` | 2 | Lean or the sandbox could not run or was stopped, or files of Mathlib are missing on this computer. This says nothing about the study |

A mistake in the command itself also ends with exit code 2, and prints no
verdict. Scripts should add `--json` and read `verdict`. `PASS` is printed to
standard output, everything else to standard error.
[Troubleshooting](troubleshooting.md#rechecking-a-study) explains each reason.

A pass covers the formal statements only. If a theorem is weaker than the text
says and `Audit.lean` repeats the weaker statement, the check still passes. To judge the result, read the
statements in `Audit.lean`, compare them with `theorem_mapping.md` and the
written derivation, and look for a missing assumption or an endpoint case.
Lean cannot tell you whether a result is new or worth knowing.

## Confirm you have the published files

`SHA256SUMS` travels with the study, so on its own it only shows that the
files agree with each other. To compare with the website, copy the study's
`sha256sums` value from the
[catalogue file](https://oamd-org.github.io/catalogue.json) and add it.

```sh
bin/oamd recheck ../oamd-research/research/OAMD-2026-0003 \
  --manifest-sha256 THE_VALUE_YOU_COPIED
```

If you build or edit anything inside the study folder, the check reports the
new files. Use a fresh clone.

The longer spelling `bin/oamd recheck-edition --record FOLDER` from version 0.1.0
still works.
