# Replay a single-module Lean study

Use this private workflow when the mathematics exceeds the algebraic
generator. A study bundles a derivation and its evidence. The CLI runs Lean
again, constructs a fresh axiom report and renders a local reading page.
This is a reproducibility check. Only the separate release pipeline can
issue public identifiers or update a catalogue.

## Prepare the research archive

Use one ZIP with one top-level directory and regular files only. Keep the
archive within 16 MiB, each file within 8 MiB, the sum of file sizes
within 32 MiB and the count at most 256. Use ASCII file names containing
letters, digits, underscores, periods or hyphens. Begin each path component
with a letter, digit or underscore. Use stored or deflated entries.
Avoid directory entries, symlinks, case collisions and hidden files.

Include these files under the top-level directory.

- lean/Main.lean contains the entire proof module, at most 1 MiB.
- lean/lean-toolchain, lean/lakefile.toml and lean/lake-manifest.json match
  the pinned files in this repository byte for byte.
- A PDF and its source, a theorem map, a separate review and a prior-work
  comparison document the evidence. Include model disclosure, assumptions,
  derivations and reproduction instructions. The three documents named in
  the plan must be distinct UTF-8 Markdown or text files.
- SHA256SUMS contains all other files sorted by relative path in ascending
  ASCII order. For each entry write the lowercase SHA-256, two spaces, the
  path relative to the top-level directory, and a newline.

## Prepare the separate checks

A second reader should produce Audit.lean from the independently recorded
specification. Begin with `import Main` on a line by itself. Write an
`example` with the intended expanded type for each principal result, applying
the named declaration. Inspect imported definitions, hidden premises,
quantifiers and any implicit coercions. Never infer equivalence just from
a declaration name or a successful compile. Check the witnesses for
attainability and compare the paper independently.

Prepare a trusted JSON plan outside the submission after reviewing the
archive and audit. Use the real file digests from `sha256sum` and the
fully qualified declaration names. The following illustrates the schema.
The two digest placeholders are intentionally invalid.

```json
{
  "id": "LOCAL-01",
  "title": "Title from the manuscript",
  "domain": "Mathematical field",
  "summary": "What the proposed result asserts and its restrictions.",
  "archive_sha256": "replace with the reviewed ZIP digest",
  "audit_sha256": "replace with the reviewed audit digest",
  "paper": "paper/main.pdf",
  "mapping": "theorem_mapping.md",
  "review": "review.md",
  "prior_work": "novelty_assessment.md",
  "targets": ["Research.mainTheorem"]
}
```

The replay command reads paths from the repository root. Absolute paths
are safest when invoking it through another script.

```sh
bin/oamd recheck-study --plan /path/plan.json --archive /path/study.zip --audit /path/Audit.lean
```

## Interpret the result

On success open index.html in the reported preview directory. Each run
checks the byte digests and pins, compiles Main, executes Audit, asks
Lean for the axiom dependencies of the plan's targets and replays Main
with a fresh process. Only the compiled module is passed to each new
isolated workspace. No submitted build script, Lake configuration or
precompiled object is executed. The page includes fresh logs, a JSON
report, the plan, downloads and a manifest. The output path depends on
its contents. A changed existing preview is rejected. A failed run cannot
refresh any old successful preview.

Use only a trusted checkout and a plan reviewed independently of the
submitter. The CLI binds files to the supplied digests. It cannot identify
a dishonest reviewer, validate the contents of a PDF, prove that an audit
fully states the intended claim, or make arbitrary metaprogramming safe
for publication. The input screen may reject unsupported declarations
even in comments. Retain sandbox isolation for every generated input.
The report concerns the named declarations relative to the pinned Lean
kernel and library. It establishes neither human review nor novelty.

## Resume a batch of reviewed studies

Use this option for durable, local rechecks. Point OAMD_DATA at the
private directory used by this installation. Keep it separate from any
static website. Submit a plan, sealed archive and independent audit for
each study. You can then delete the staging copies without losing the
inputs to the recheck.

```sh
bin/oamd study-enqueue --plan /path/plan.json --archive /path/study.zip --audit /path/Audit.lean
bin/oamd study-list
bin/oamd study-next
bin/oamd backup
```

The controller validates all three inputs and stores their bytes in
SQLite. An exact duplicate returns the original record. A revised plan
or archive with updated digests creates another record, even under the
same study name. The queue digest covers the name and all three inputs
with explicit lengths. The archive and audit digests in the plan refer
to the individual files.

Use study-list at any time, including during a long replay. It reads
a committed snapshot without claiming the worker lock or creating a new
database. RUNNING is the last recorded state. It can persist after an
interruption and does not by itself establish that a worker is alive.

Each study-next call runs one isolated replay. It holds the local writer
lock through the check. A second writer must try later. After an
interruption the next call resumes the unfinished record by repeating
the replay once. A second interruption marks it FAILED and advances
to other work. A normal failure is terminal. Use the one-off command
above in a secure workspace to diagnose it. Preserve failed inputs and
review any revision before submitting again.

CHECKED means a private replay succeeded. For the checked record, open
`$OAMD_DATA/studies/<result.evidence>/index.html` and verify SHA256SUMS
against the files there. A listing is a historical receipt. Use the
one-off check for fresh evidence. IDLE means no unfinished records
remain. Inspect study-list for failures. The queue cannot assign public
IDs, update the release catalogue or certify originality. The backup
command includes the database and evidence directories. Preserve the
entire backup when moving the controller to another machine.
