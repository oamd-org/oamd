# Changelog

Versions follow [semantic versioning](https://semver.org). Before 1.0, any
release may change commands or file formats.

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
