# Replay a single-module Lean study

Use this private workflow when the mathematics exceeds the algebraic
generator. A study bundles a derivation and its evidence. The CLI runs Lean
again, constructs a fresh axiom report and renders a local reading page.
This is a reproducibility check. Only the separate release pipeline can
issue public identifiers or update the public catalogue.

## Prepare the research archive

Use one ZIP with one top-level directory and regular files only. Keep the
archive within 16 MiB, each file within 8 MiB, the sum of file sizes
within 32 MiB and the count at most 256. Use ASCII file names containing
letters, digits, underscores, periods or hyphens. Begin each path component
with a letter, digit or underscore. Use stored or deflated entries.
Avoid directory entries, symlinks, case collisions and hidden files.

Include these files under the top-level directory.

- lean/Main.lean contains the entire proof module, at most 1 MiB. To compile
  drafts of it in the sandbox, use `bin/oamd try-lean Main.lean`.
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
specification, before opening Main.lean.

**OAMD cannot notice a theorem that is weaker than the text.** If Audit.lean
repeats the weaker statement, every check passes. Only a reader who compares the
Lean statement with the written claim can find this.

Begin with `import Main` on a line by itself. Write an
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

Paths are relative to the folder you are in. Absolute paths are safest
when invoking the command through another script.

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
to other work. If Lean could not run or finish, the study stays queued, the
attempt does not count and the exit code is 2. A normal failure is terminal. Use the one-off command
above in a secure workspace to diagnose it. Preserve failed inputs and
review any revision before submitting again.

CHECKED means a private replay succeeded. For the checked record, open
`$OAMD_DATA/studies/EVIDENCE/index.html`, where study-list prints the
full path, and verify SHA256SUMS
against the files there. A listing is a historical receipt. Use the
one-off check for fresh evidence. IDLE means no unfinished records
remain. Inspect study-list for failures. The queue cannot assign public
IDs, update the release catalogue or certify originality. The backup
command includes the database and evidence directories. Preserve the
entire backup when moving the controller to another machine.

## Rehearse a reviewed study offline

For a complete private study with a second, expanded statement audit,
a trusted reviewer can commit to the exact inputs before a rehearsal.
This path has no publication action. Keep every output directory private.

It takes three Lean replays. Check the study once. Put the records of that
check, listed below, into a second archive and check that one too. Then
rehearse it. An archive without these records is refused.

Use the standard study plan with paper/main.pdf, theorem_mapping.md,
verification/review.md and novelty_assessment.md. Include the original
audit as lean/Audit.lean. See the REQUIRED paths and metadata checks
in [rehearsal.py](../oamd/rehearsal.py). List nonempty test files under
tests/ in metadata.json. Include a private replay report, replay.log
and a complete ordered declaration audit in verification/axioms.json.
Both historical records must match the source and installed versions.
A report about an earlier assembly remains historical evidence only.

Prepare Expanded.lean independently from the intended claims. Include
one example per target and use the fully qualified names. Document the
review scope and unresolved issues in a separate UTF-8 text file.
After independent correspondence review, freeze a JSON object outside
the archive. It must contain exactly these fields.

- scope is private-correspondence-v1 and verdict is pass.
- targets is the plan's ordered list of principal declarations.
- declarations lists all names in verification/axioms.json in order,
  including the main targets. Review the list for omitted dependencies.
- plan_sha256, archive_sha256, source_sha256, audit_sha256 and
  manuscript_sha256 hash respectively the original plan, ZIP,
  lean/Main.lean, original Audit.lean and paper/main.tex.
- expanded_sha256 and correspondence_sha256 hash the separate expanded
  check and review text. Use lowercase SHA-256 of each exact file.

Keep the SHA-256 of the completed record in a separately trusted review
log. Supply this previously approved value as REVIEW_DIGEST. Calculating
a new digest from an incoming submission would defeat this check.
A digest establishes a byte commitment. It cannot identify a reviewer,
interpret a verdict, establish novelty or grant reuse rights.

```sh
bin/oamd rehearse-study --plan /path/plan.json --archive /path/study.zip \
  --audit /path/Audit.lean --expanded /path/Expanded.lean \
  --correspondence /path/review.txt --seal /path/seal.json \
  --seal-sha256 "$REVIEW_DIGEST"
```

The command compiles the archived Main.lean, checks the expanded types,
queries the full named axiom list, compares it with the earlier record
and runs fresh kernel replay in isolation. The original audit is bound
but only the expanded audit runs here. Use recheck-study for the
original audit. Successful output is under build/rehearsals in a
directory named for the SHA-256 of its manifest. The generated page links
the unchanged archive and the new evidence. No submitted HTML, Python,
TeX or build script is executed to render the page. Treat downloads as
untrusted. Run again to compare a complete fresh rebuild. A changed
existing target directory fails closed. Preserve the review inputs
separately since this disposable preview is outside database backups.

### Offline Git delivery

After checking links and before installing the preview, rehearse-study
creates two disposable local Git repositories. Git must be available
in the worker's system path. The records branch receives the downloads
and their SHA256SUMS. The gh-pages branch receives the same downloads,
the generated index and stylesheet, and its own full SHA256SUMS.
Both tags use private-study- followed by the web manifest digest.
Only the controller's flat file set is staged. The ZIP stays opaque.

The command reopens the tagged archive before creating the website,
retries both installations and compares the committed files with the
expected bytes. A moved tag, changed download or manifest mismatch
stops installation. The delivery result contains the number of shared
downloads, excluding manifests, and the digest of the records manifest.
Git hooks, inherited Git configuration, prompts and remote protocols
are disabled. The repositories are discarded. This checks restart from
a completed archive in a single run. No remote upload, persistent
deployment retry or public activation occurs.

## Resume a reviewed delivery

Use this path when a study has passed study-next and the additional
correspondence review described above is available. Take STUDY_DIGEST
from the sha256 field of the intended CHECKED row in study-list.
Two revisions can share a name. The study digest, archive digest,
directory digest and independently trusted review digest are distinct.

~~~sh
bin/oamd study-list
bin/oamd rehearsal-enqueue --study-sha256 "$STUDY_DIGEST" \
  --expanded /path/Expanded.lean --correspondence /path/review.txt \
  --seal /path/seal.json --seal-sha256 "$REVIEW_DIGEST"
bin/oamd rehearsal-next
bin/oamd rehearsal-list
bin/oamd backup
~~~

The controller reads the exact original inputs from SQLite. It verifies
the parent manifest, replay log, selected declarations, digests and
review bindings on submission and again before Lean runs. It stores the
review bytes, so the original staging paths are unnecessary after enqueue.
An exact duplicate returns the previous record. A changed review needs
its own independent commitment. Treat the database, evidence parent
directory and controller checkout as trusted single-writer storage.

Each rehearsal-next handles one job under the writer lock. After a crash
it retries the complete verification once and compares any installed
evidence with the fresh build. A second interruption or ordinary error
marks that job FAILED. Inspect the original inputs and run the one-off
rehearsal in isolation to diagnose failures. Do not edit a failed receipt.
The read-only rehearsal-list command also works during execution. Its
RUNNING state alone does not establish process liveness.

REHEARSED records an offline Git comparison and fresh proof check.
Open `$OAMD_DATA/rehearsals/EVIDENCE/index.html`, where rehearsal-list
prints the full path, after checking its manifest. A receipt describes a past run. Neither listing
nor resubmission replays a completed job. A backup includes the database,
the original studies and the rehearsals. Restore them together into an
empty private directory. The rehearsal queue has no publication path.

## Assemble a private collection after restart

Save the study digest, external review digest and result evidence digest
outside the database when a rehearsal succeeds. Use a JSON array with
one object per selected revision. Each object has exactly three keys,
`study_sha256`, `seal_sha256` and `evidence`, each a lower-case SHA-256
digest. Get the first two from the reviewed inputs and the last from
the completed rehearsal. Retain the trusted copy separately. Rebuilding
pins from a suspect database defeats this check.

```sh
bin/oamd rehearsal-catalogue --plan /absolute/path/to/pins.json
```

This command requires the restored SQLite database, studies and rehearsals.
It checks both sets of files, reconstructs each reviewed preview, verifies
the saved declaration and replay log, and assembles a local archive and
static mirror in disposable Git repositories. Both tags are read back
twice. The final local directory under build/private-collections uses the
site manifest digest. An identical rerun checks and reuses those bytes.
Open index.html locally. No public identifiers, release transitions,
credential use or network operations occur in this command.

Select at most sixteen studies and one revision per private identifier.
The reader expects topic tags in metadata, plain text, JSON, Markdown
or Python control files, a single manuscript article with a heading,
and a restricted set of structural HTML and MathML tags. It reconstructs
the article, replacing the page wrapper and navigation. All original
archive bytes remain available in study.zip. Treat downloads as untrusted.
The direct links include the expanded proof check and AI correspondence
report. The local terms and attribution records remain private.

This is a check of previously recorded evidence. It runs no new Lean
proofs. To obtain fresh verification, use the standalone replay above.
The private catalogue makes no rights determination or originality
claim. Production needs its own qualification and activation.

To inspect the proof material that can carry over to a separately
reviewed edition, see [the inventory command](editions.md).
