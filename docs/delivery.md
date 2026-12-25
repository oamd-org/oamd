# Archive and website delivery

You do not need this page to use OAMD. It is for people who want to build on its
code.

## Current status

Version 0.1.1 has no publishing command. It can rehearse a release offline
with `bin/oamd shadow`. The code that would talk to GitHub is tested only
against in-memory stand-ins, and no command uses it. `bin/oamd cycle`
refuses to run if `publish` is set to true.
The rest of this page describes that code for anyone who builds on it.

For arbitrary single-module Lean studies, see [edition checks](editions.md).
Their validator accepts a separately reviewed set of distribution files
and retains both statement checks. No CLI command publishes them.

## What a revision contains

Only verified candidate notes that passed correspondence, prior-work and
release checks enter the delivery code. The research archive contains
a catalogue, papers, Lean projects, audit logs, disclosure, prior work,
review evidence, licences and the combined library when applicable.
The website contains the same research bytes plus generated pages, feeds
and styles. Both contain the same snapshot.json with SHA-256 hashes for
the shared files and web pages. A fixed list of paths rejects unexpected
files, symlinks and missing artefacts. The manifest detects mismatches.
It is not an external signature.

The research repository owns the records branch, tags and GitHub releases.
A separate website repository owns the gh-pages branch and matching tags.
The controller does not modify either main branch. Research links use
the note's version tag, independent of the latest branch head. Retractions
retain their record, display a notice and leave the combined library.
Earlier versions remain available by tag.

## Deployment prerequisites

The transport expects two different repositories and separately scoped
contents-write credentials. OAMD_REPO and OAMD_GITHUB_TOKEN designate
the research archive. OAMD_SITE_REPO and OAMD_SITE_TOKEN designate the
static site. Keep credential values outside Git, the worker environment,
generated pages and review prompts. The operator still needs to verify
repository visibility, branch protections, permissions and Pages settings
before any production activation. No change to DNS or Pages is performed
by this code.

## Ordering and recovery

The transport uses [Git tree entries](https://docs.github.com/en/rest/git/trees#create-a-tree)
with inline UTF-8 text and existing blob IDs from the verified parent
in the same repository. Binary content, NUL-containing files and text
beyond a local 2 MiB escaped-text budget use separate blob uploads.
The complete tree is checked against the expected file hashes before
creating a tag. No change is written by the public CLI.

Check [GitHub request limits](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api)
for the actual deployment. An offline request count cannot establish
live capacity. The low-level adapter returns an error on refusal. An
operator enabling a transport needs a retry policy for temporary
failures and rate-limit responses that retains the exact pending pair.

GitHub cannot atomically change two repositories. The controller reserves
one delivery in SQLite before calling the transport. Both targets undergo
read-only preflight. Existing managed branches must match their recorded
file hashes. Unrelated research packages cannot disappear or change when
a new revision is added. The archive and release go first. The website
can temporarily lag the archive. Its old downloads and immutable version
links remain usable.

If a request fails, retain the same ledger, job, revision, prompt records,
toolchain and renderer. Retry the same payload. Existing tags must match,
and branch updates must fast-forward. A retry of an old completed tag
cannot rewind either branch. Another delivery waits until this one is
reconciled. Unrelated scientific work can proceed. The pending delivery
clears in the same SQLite transaction that records publication.

After the retry cap, inspect `bin/oamd status`, the pending key, both
branches, tags, manifests and research release. If they agree with the
expected transition and the original fault is resolved, use
`bin/oamd retry-delivery --id OAMD-YYYY-NNNN` with the affected identifier.
It resets the failure count on that specific pending job. It sends no
requests and grants no publication authority. Preserve evidence and
investigate discrepancies before any further attempt. Never force-push
or overwrite a conflicting tag.
