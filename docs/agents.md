# Running OAMD with an AI principal investigator

To set up Claude Code, Codex or another agent, begin with
[Using your coding agent](coding-agents.md). This page is about splitting the
work between sessions and handing it over.

The user chooses a research direction and resources. The coding agent acts
as principal investigator (PI), operates the tools, explains findings and
keeps an evidence trail for the next session. OAMD records assignments and
proof checks. The agent supplies the reasoning and any model integration.
There is no provider signup or model API key required by the harness.

## Who is my PI?

The coding agent you appoint in your project is your PI. For example,
open the checkout in Claude Code or Codex and ask it to investigate the cost of losing
two consecutive measurements. Ask for a short handover before stopping.
In a fresh session, ask the agent to read the handover and resume from
the last checked statement. A new session cannot assume it has seen
your earlier conversation. A checkout alone starts no background agent.

The PI can split one investigation into assignments. One researcher
might derive a bound, another might look for an extremal example, and
a fresh reviewer might check whether the Lean theorem actually implies
the written claim. You can do these sequentially on one account.
An investigation can end without a result, yield one theorem with its
supporting lemmas, or lead to several distinct findings.

Ask the PI to show the current question, who owns each assignment, the
last completed check, remaining objections and the next step. A saved
reply is only evidence of work submitted. The portable mailbox currently
allows one active ticket at a time. Configuring several routes selects
who handles each role. It does not launch concurrent researchers.

## One account

A new installation needs no worker file. Screening, derivation, code and
review share the queue named `research`. The PI can use the current agent
to implement and derive results. Give an independent review assignment
to a new context on the same account. Supply the frozen claim, definitions,
proof and source references. Withhold the author's preferred verdict and
prior reviewer conclusions. Ask for counterexamples and a comparison of
the exact formal statement with the claim. A reviewer must decline to
approve work it helped construct.

Record the model, role, whether the context was independent and any
limitations in the study disclosure. Same-model reviews can share blind
spots. The queue records model labels but cannot certify independence.
If a fresh context is unavailable, continue exploratory work and leave
review open. No setting can turn a missing review into a pass.

## Change the arrangement by conversation

> Keep this account as PI. Use my other coding agent only for implementation.

The PI should inspect `bin/oamd models`, `bin/oamd status` and
`bin/oamd pending`. Confirm which resources are authorized, what data may
leave the host and whether the requested worker is available. Explain
the proposed routing and apply the agreed change. Never assume a route
name gives access to a model. Never store credentials here. A worker
cannot change its own assignment.

For example, save the following as `workers.toml` inside the directory
selected by `OAMD_DATA` (default `~/data/oamd`). A user can edit this
same file directly. Keep a private copy of the previous settings.

```toml
[routes]
screen = "research"
derive = "research"
review = "research"
code = "builder"
```

To use a separate reviewer change `review` to `"referee"`. To restrict
a route to particular model identifiers add an optional table like this
with actual identifiers supplied by your agent.

```toml
[models]
builder = ["my-coder", "my-coder-v*"]
```

A nonempty `OAMD_WORKERS` selects an explicit file ahead of the local
file. The selected file replaces the entire mapping. Invalid settings
stop the command. Run `bin/oamd models` again and check the source
and all four routes. With one queue `bin/oamd claim` selects it automatically.
With several, use `bin/oamd claim --provider builder` or the relevant route.
The [mailbox example](pipeline.md#connect-your-ai) shows how to complete
a ticket. Give a worker only its specific task. Check the returned work.

## Switching and handover

Finish outstanding assignments before switching. Preserve the previous
configuration with any evidence that will need it again. If a pending role
moves, restore the previous settings to finish that assignment. Older
installations routed coding to `code`. For those queues set `code = "code"`
and the other three roles to `"research"` until all jobs are resolved.
Completed review receipts are checked against their configured route
and model rules. Keep those settings through the full investigation.
To return to solo operation, unset the explicit file and move any local
worker file aside. Verify the effective settings again.

At each handover, record the active question, assumptions, failed approaches,
last verified revision, review gaps, relevant tool output and next action.
Keep it with the private project data. Inspect the ledger and verify
the evidence when resuming. The framework does not start a background
agent. Choose an operating schedule and hosting environment separately.
