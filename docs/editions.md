# From a private study to a reviewed edition

Use the same independently saved receipt pins as for the
[private catalogue](studies.md). With the local controller idle, run

~~~sh
bin/oamd rehearsal-inventory --plan /absolute/path/to/pins.json
~~~

The command recovers both completed queue records and checks the primary
and expanded verification logs against the actual names and dependencies.
It returns a manifest digest for each proof bundle, file and control counts,
and the number of primary claims and audited declarations. These counts
can overlap. It does not allocate identifiers, export files or contact a
publisher. This is an integrity check of existing evidence. For a new
Lean run use the replay commands in the study guide.

## What crosses the boundary

The Python module oamd.edition provides offline building blocks for a
trusted controller. All arguments are untrusted until checked against
independent records. Keep the writer lock and use a trusted installation.
Neither the research ZIP nor a generated document supplies authorization.

1. Call proof with the database, state directory and one set of three
   receipt pins. This selects the original and expanded Lean sources, the
   installed dependency locks, both logs and the listed test assets.
   It builds a new report with the exact dependencies and digests.
   It carries forward the checked topic labels from the sealed metadata.
   Labels are unique strings of up to 64 lowercase ASCII letters, digits
   and hyphens starting with a letter or digit. Each record has 1 to 32.
   They appear in the catalogue and travel with each revision. Retain
   the proof manifest digest outside the working tree.
2. For each planned edition, prepare a separate dictionary of file bytes
   using exactly the names in DOCUMENTS. Supply a clean manuscript, PDF,
   HTML article, bibliography, readable derivation, proof map, comparison
   with existing work, disclosure, checks, citation, terms and notices.
   The citation version must be the stable identifier followed by -v and
   the revision number. Use fully qualified names in the map.
   The builder reconstructs the article using restricted HTML and MathML.
   It never copies the private ZIP, seals, site, review assignments or
   private metadata. Check the complete output independently, including
   file content, control code, embedded fonts, PDF metadata and links.
   Text screening and a PDF signature check cannot certify those facts.
3. Use assemble to obtain candidate bytes for review. Supply controller
   history for one stable identifier. Each row contains id, version, date,
   state, reason and previous. The first issue has version 1, ISO date in
   the identifier year, state issued, empty reason and null previous.
   Each correction or retraction increments the version, names the reason
   and binds the previous SHA256SUMS digest. Use corrected or retracted.
   A retraction is terminal. Supply the exact previous edition for updates.
4. Keep the seven decision records outside the package. Each JSON record
   contains check, sha256 of the candidate SHA256SUMS, verdict and a
   substantive assessment. The checks are rights, attribution, literature,
   correspondence, disclosure, distribution and clean_replay. Include
   actual evidence in each assessment. A trusted controller must establish
   provenance, reviewer independence, rights and a clean installation
   replay before accepting a pass. Independently pin the review JSON bytes
   with format oamd-edition-review-v1, the original pins, sha256 of the
   edition manifest, and checks mapping each check to its record digest.
   A digest authenticates nothing unless its source is trusted.
5. Call validate with the database, state directory, pins, history,
   documents, prior tree or None, review bytes, externally retained review
   digest and evidence dictionary. It reconstructs the exact bytes, checks
   decisions and reruns Lean twice in isolation. Both sets of declarations,
   logs and kernel replays must agree. A runner change can require a new
   rehearsal. Retain the validated manifest digest in trusted state.
6. Call pair with the trusted prior catalogue, changed identifier,
   validated digest map, edition trees, reviewed website and its separate
   manifest digest. It checks the change against the prior catalogue,
   preserves other studies, and emits matching archive and site dictionaries
   plus a version tag. The site requires the framework pages, guide and
   one landing page per result. Review navigation, links, corrections,
   feed, catalogue, static assets and exclusions from reuse before
   approving its digest. Never take approved digests from a submission.

These are library interfaces for offline qualification. There is no
production command, signing service, automatic rights determination or
network operation in this module. The operator must separately qualify
the renderer, durable delivery and recovery, review authority and
activation policy. See [delivery](delivery.md).

## Repeat the formal checks on a received edition

Use a trusted installation with a prepared dependency cache. Obtain
the edition's manifest digest independently from the catalogue for the
specific revision. Check the revision history for corrections or
retractions. Write down the assumptions, quantifiers and conclusion
before reading the formal proof. Compare them with theorem_mapping.md,
the definitions in lean/Main.lean and the statements in lean/Audit.lean
and lean/Expanded.lean. Try an endpoint or degenerate case. Check any
claim of attainment separately from the bound it attains.
Use a fixed, read-only result directory under a trusted parent.

~~~sh
bin/oamd recheck-edition --record "$OAMD_RECORD" --manifest-sha256 "$OAMD_EXPECTED"
~~~

The command checks the directory layout, individual file digests,
dependency pins and named targets. It repeats both isolated Lean
checks with fresh replay and compares the transcripts. It does not
enqueue work, use a provider, allocate identifiers or write a release.
The status belongs to the selected revision. Check separately for later
corrections or retractions. The result covers only the formal replay.

## Recover independent reviews from the mailbox

Use `oamd.edition_review` when the controller records the seven checks
through the [agent mailbox](agents.md). This is an optional adapter for
the validation step. It works with the one-account configuration.
The PI is responsible for establishing independent contexts and
reviewing the evidence. A context digest commits to a controller
record identifying a session. It cannot establish who operated it.

1. Freeze the edition and retain its SHA256SUMS digest. For each
   check, gather supporting files as a dictionary of names to bytes.
   Take the SHA-256 digest of `study.manifest(files)`. For clean_replay
   include verification/build.log, verification/expanded.log and
   verification/report.json from an independent installation, with the
   installation record. Check the origin of these files separately.
2. Call `assignment(binding, check, evidence, context)` with the
   edition digest, check name, supporting manifest digest and reviewer
   context digest. Enqueue the returned job and exact prompt with role
   review. Give the reviewer read-only access to the corresponding
   files through a trusted channel. No documents are sent automatically.
   Record the actual reply and model against the claimed ticket.
3. In trusted controller state, keep a JSON object with format
   `oamd-review-roster-v1`, sha256 of the edition manifest, the original
   three pins under pins, a list of author context digests under authors,
   and reviews keyed by all seven check names. Each entry holds context,
   model, request, reply and evidence. Use the mailbox request digest,
   exact model label, SHA-256 of the UTF-8 reply including whitespace,
   and the supporting manifest digest. A reviewer may cover multiple
   checks but must be independent of all authors. Keep all supporting
   files and a separately trusted roster digest outside the submission.
4. Under the writer lock, call `edition_review.validate(db, folder,
   pins, history, documents, prior, roster, external_pin, supporting)`
   with raw roster bytes and the seven supporting file dictionaries.
   The adapter checks the trusted receipt, recorded replies, positive
   verdicts and matching independent transcripts. It runs the regular
   two-pass validator before storing an idempotent private SQLite receipt
   in edition_receipts. Repeating validation reruns Lean.

Treat missing evidence, a declined assignment, a changed roster or an
incomplete review as a hold. A new assignment needs its own reviewed
record. The controller must enforce current policy and reject superseded
approvals. Neither a mailbox reply nor a receipt grants release authority.
Never store account credentials in the supporting files or roster.
