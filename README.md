# OAMD · Open Autonomous Mathematical Discovery

A research harness for theorem discovery, exact checks and reproducibility.
Early supervised development. See [the mathematical protocol](docs/methodology.md).
This checkout contains a narrow algebraic pilot. Formal qualification is required
before research cycles. The CLI prevents public deployment.

## Start locally

Use Python 3.12+ and uv. Run `uv sync --locked`, then `bin/oamd doctor`,
`.venv/bin/python -m unittest discover` and `bin/oamd cycle --dry-run`. Open
`build/benchmark/site/index.html`. A blocked Lean check leaves a draft.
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

The original single-repository release experiment is retained for offline
tests only. Production requires separate research and website targets, a
qualified proof environment and explicit activation. Do not deploy the preview.
