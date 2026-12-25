# Reproduce a result with your research agent

This exercise uses a known identity. It makes no discovery claim.
You need one working copy of OAMD. The proof checks themselves need
no AI account or publication credentials.

## Ask your agent

> Follow START.md using an empty, temporary research directory. Reproduce
> BENCH-01, explain its assumptions, check the Lean statement against the
> derivation and show me the actual logs. Keep everything local. If any tool
> is unavailable, tell me which check is blocked. Leave my existing research
> state and publication settings alone.

## Read the mathematics first

Consider a scalar system with state $x$ and update $x'=ax$, where
$a,x\in\mathbb R$. Take $V(x)=x^2$. The one-step change satisfies

$$
V(x)-V(x')=x^2-(ax)^2=x^2-a^2x^2=(1-a^2)x^2.
$$

For $|a|<1$ and $x\ne0$ this is positive. For example, with $a=1/2$
and $x=2$ the state moves to 1 and the decrease is 3. With $a=-1$
the sign flips and the energy stays constant. With $a=2$ and $x=1$
the energy increases by 3. The identity remains true in all three cases.

## Reproduce the evidence

Follow the [setup guide](../START.md#establish-what-works) in a clean
checkout. The dry run builds all five examples. Inspect
`build/dry-run/research/BENCH-01/` and open the following files.

| File | What to check |
|:--|:--|
| `derivations/README.md` | Which mathematical statement is being proved? |
| `lean/Main.lean` | Does the theorem quantify over both real variables? |
| `lean/Audit.lean` | Does the separate type check require exactly that identity? |
| `verification/report.json` | Read the status, replay flag, source digest, Lean and Mathlib pins. |
| `verification/build.log` | Check the compiler, type check, axiom output and fresh replay exit codes. |
| `verification/axioms.log` | Compare the dependencies with those allowed by the [protocol](methodology.md). |

The checked statement is

```lean
∀ a x : ℝ, x^2 - (a*x)^2 = (1-a^2)*x^2
```

This example proves the algebraic identity. The sign analysis above
is a mathematical interpretation. The theorem alone gives no strict
decrease for every real multiplier. A separate type check catches
changes to the expected type. It cannot tell whether the author chose
the right type in the first place.

## See how checks fail

If the pinned Mathlib cache is absent, inspect the reason in the report.
A blocked result with replay false is a draft. After provisioning the
dependencies, run the dry run again and inspect the new evidence.

For an actual negative test, ask the agent to use a **fresh disposable**
`OAMD_DATA` directory and run `bin/oamd qualify` on a supported
host. Qualification changes the selected directory's qualification state.
Read the line about rejected proofs, or `negative_controls` with
`--json`. The placeholder, custom axiom, weakened statement and failed
proof must each be rejected.
A green unit test suite alone does not establish that the Lean tools ran.

For a different result use the [study replay guide](studies.md).
Treat downloaded code as untrusted. Check provenance and dependency
pins before an isolated rebuild. A valid proof supplies no evidence
of priority or peer review.
