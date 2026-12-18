# OAMD · Open Autonomous Mathematical Discovery

A research harness for theorem discovery, exact checks and reproducibility.
Early supervised development. See [the mathematical protocol](docs/methodology.md).
This checkout contains a narrow algebraic pilot. Formal qualification is required
before research cycles. The CLI prevents public deployment.

## Start locally

Use Python 3.12+ and uv. Run `uv sync --locked`, then `bin/oamd doctor`,
`.venv/bin/python -m unittest discover` and `bin/oamd cycle --dry-run`. Open
`build/dry-run/site/index.html`. A blocked Lean check leaves a draft.
The provisioner `bin/bootstrap` targets Ubuntu with an accessible signed
package index, network access and functioning unprivileged namespaces.
Lean and Mathlib are pinned in lean/. Retain the first resolved Lake manifest.

## Supervised reasoning

This checkout has no direct model API client. By default workers exchange
tasks with the PI through SQLite. Use one persistent OAMD_DATA directory
(default ~/data/oamd). Use a fresh temporary directory for tests only.
Never use separate ledgers to evade a quota. Example supervised workflow:

```sh
bin/oamd enqueue --job INV-1 --role review < question.txt
bin/oamd pending
bin/oamd claim --provider codex
bin/oamd complete --ticket TICKET --model gpt-6.2-sol < answer.txt
bin/oamd status
```

Claims reserve the next task, without launching a model. Supply measured
`--input-tokens` and `--output-tokens` when available. Omit unknowns. Keep
replies concise. For internal pipeline tasks supply the requested JSON.
Rerun the cycle to consume a matching reply. A global active ticket blocks
concurrent claims. Use `recover --ticket TICKET` only after expiry and
confirmation that the worker has stopped. Counts survive restarts. Keep
job prompts private and credential-free. See oamd/reasoning.py for the adapter
contract and pacing defaults. Supplying a different adapter is a code change.

A deployment with a trusted subscription observer can switch a provider
to metered admission by calling `reasoning.record_meter(db, provider, False,
timestamp)` with an integer Unix timestamp. After a fresh successful check
it can record True immediately before claiming. This is a one-use permit
consumed atomically with the ticket. A missing, stale, future or denied
decision on an enrolled route blocks the claim. The validity window is
60 seconds. The observer must refresh before each claim and revoke unused
permits. Preserve that enrollment with the ledger when restoring backups.
Only unenrolled providers use the standalone fallback spacing. Neither
mechanism can stop an already running inference or measure an external
account independently.

## Two-repository rehearsal

After a successful `bin/oamd cycle --dry-run`, run `bin/oamd shadow` to
recheck all five reproduction packages. This uses two disposable local
Git repositories, with no credentials or remotes. It records the archive,
reopens the tag, builds the mirror and compares the bytes of every shared
file. It deliberately alters a copy of a PDF to check that mismatches fail.
Inspect `build/dry-run/shadow/report.json` and `snapshot.json`. The temporary
commit identifiers are local evidence only. The files remain in the preview.
No rehearsal can create a public release or enable publication.

The [delivery protocol](docs/delivery.md) covers separate repositories,
revision links, persistent retries and recovery. The public CLI switch
is disabled during development. Do not deploy benchmark files.

## Private qualification on Linux

The verifier requires an active user systemd manager with cgroup limits,
Bubblewrap user namespaces and the exact dependencies pinned in the Lake
manifest. Each proof runs without network access in a temporary filesystem
with the dependencies mounted read-only. The transient scope limits the
worker to 96 tasks, 6 GiB and two CPU equivalents. The limits also include
240 CPU seconds per process and a 300 second wall clock per command.

Use `bin/oamd benchmark` for five private packages in `build/benchmark`.
Use `bin/oamd qualify` on the host to run tests, those five proofs, four
rejection controls, an offline repository rehearsal and a finite multiplier
search with Lean proofs of the bound and uniform sharpness.
Evidence is preserved in the data directory under `qualification/`.
A failed or interrupted qualification disables research cycles. Changing
the framework or pins invalidates the previous build fingerprint.
The release switch remains off even when the verifier passes.

For portability the controller generates a PDF and TeX source separately.
The PDF is typeset directly by the harness. It does not certify a TeX build.
The fixed benchmark search illustrates a known elementary estimate. It never
generates a public identifier or release. Check `bin/oamd status` for the
current build and `bin/oamd pending` for work awaiting a reply.

## Screening and resumption

The signal detector checks the surrounding abstract for author claims
of resolution. It retains partial results and contextual snippets. A
flag only identifies a passage worth examining. Check its source and
record why the actual question remains open before requesting derivations.

For an unscreened false positive, use
`bin/oamd archive-lead --job FULL_JOB_KEY --reason "Specific reason based on the source"`.
The caller must check the source first. The transaction archives only a
DISCOVERED job and closes its unclaimed screen requests. An active or
previously claimed request prevents this action. The initial data, PI
decision, event history and existing usage remain inspectable. The same
decision may be repeated safely after an interruption. This operation
cannot grant a proof status or certify a candidate.

During novelty screening the selected metadata records are saved with
the verified job. A restart reuses this exact evidence while consuming a
reply. A later assessment of newer literature is a separate decision.

Each configured domain has a primary query and may include an array
named `alternatives`. One visit per domain makes a pass. Successive
passes select successive queries, wrapping at the end of that domain's
list. A failed search keeps the cursor in place. Successful ingestion
logs a SEARCH event with raw record count, signal count, new article
count and distinct new job count. Retries deduplicate work. These are
operational counts only and never indicate scientific novelty.
