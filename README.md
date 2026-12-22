# OAMD · Open Autonomous Mathematical Discovery

A research harness for theorem discovery, exact checks and reproducibility.
Start with [instructions for your AI](START.md). Bring your own research
agent or work through the CLI. This checkout supports the supervised
algebraic pipeline and [independent replay of reviewed Lean projects](docs/studies.md).
The publication switch is disabled during development. See the
[mathematical protocol](docs/methodology.md).

## Start with one AI account

Clone the framework and open the resulting directory in your coding agent.

```sh
git clone https://github.com/oamd-org/oamd.git
cd oamd
```

Tell the agent what you want to study. For example, start with this request.

> Act as my principal investigator. Set up OAMD using this account, verify
> the examples and investigate a small problem in mathematical optimisation.
> Keep the work private and tell me what you established.

The agent follows [START.md](START.md), runs the tools and maintains the
research record. One account covers all roles by default. Independent
review requires a separate context. If your agent cannot provide one,
keep the result pending review. You can add a reviewer or a coding
worker later by [discussing it with your PI or editing a file](docs/agents.md).

Try the [worked reproduction](docs/first-result.md) to see a scalar
control example, its exact proof and the failure checks. See the
[contribution guide](CONTRIBUTING.md) to report a problem or propose
a change. Private use requires no submission.

## Local setup reference

Use Python 3.12+ and uv. Run `uv sync --locked`, then `bin/oamd doctor`,
`.venv/bin/python -m unittest discover` and `bin/oamd cycle --dry-run`. Open
`build/dry-run/site/index.html`. A blocked Lean check leaves a draft.
The provisioner `bin/bootstrap` targets Ubuntu with an accessible signed
package index, network access and functioning unprivileged namespaces.
The proof runner also needs Git, Bubblewrap, prlimit and a user systemd
session. Run `bin/bootstrap` from the checkout to install the pinned Lean
toolchain and fetch the selected Mathlib modules for the examples and
study replays. It can also extend an older installation. Keep the committed
Lake manifest. If a different study needs more modules, review their names
and fetch them from the trusted checkout before running an isolated check.
Never run dependency setup from a submitted archive.

## Connect your AI

The CLI stores tasks and replies in SQLite. Your AI reads a claimed
task and supplies its answer. OAMD makes no calls to a model service.
Use a persistent OAMD_DATA directory for each deployment. Set it to a
fresh temporary directory in tests. A minimal manual exchange follows.

```sh
bin/oamd models
bin/oamd enqueue --job INV-1 --role review < question.txt
bin/oamd pending
bin/oamd claim
bin/oamd complete --ticket TICKET --model YOUR_MODEL < answer.txt
bin/oamd status
```

A claim reserves a single task. Pass the returned ticket exactly and use
the actual model identifier. The single default route `research` handles
screening, derivation, review and coding. Give reviewers a
fresh context and follow the task's requested reply format. Rerun the
cycle to consume the reply. If a worker is interrupted, inspect the
ticket before recovery. Use `recover --ticket TICKET` after its lease
expires and only when the previous worker has stopped.

To delegate, save the following example as `workers.toml` in the data
directory or set OAMD_WORKERS to the path of an alternative file.
For multiple routes, name the queue explicitly, e.g. `bin/oamd claim --provider referee`.
Keep the same mapping while jobs are in progress. A permitted model list
for a route is optional. A trailing asterisk permits a model prefix.

```toml
[routes]
screen = "reader"
derive = "solver"
review = "referee"
code = "builder"

[models]
solver = ["my-solver-*"]
```

Use `bin/oamd models` to check the effective mapping before assigning work.
A route identifies a queue. The operator supplies the model integration.
Keep credentials out of the configuration, tasks and research files.

## Two-repository rehearsal

After a successful `bin/oamd cycle --dry-run`, run `bin/oamd shadow` to
recheck all five reproduction packages. This uses two disposable local
Git repositories, with no credentials or remotes. It records the archive,
reopens the tag, builds the mirror and compares the bytes of every shared
file. It deliberately alters a copy of a PDF to check that mismatches fail.
Inspect `build/dry-run/shadow/report.json` and `snapshot.json`. The temporary
commit identifiers are local evidence only. The files remain in the preview.
No rehearsal can create a public release or enable publication.

For research outside the algebraic generator, see the
[private study workflow](docs/studies.md#assemble-a-private-collection-after-restart).
The rehearsal-catalogue command rebuilds a local collection from
independently pinned rehearsals after a database restore. It includes
the written mathematics, MathML, proofs, replay logs and provenance.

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
