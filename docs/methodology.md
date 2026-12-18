# Scientific protocol

## First research programme

Start with a narrow class where the claim, a counterexample and a certificate
can all be represented in a few hundred integers. The system should reject
most opportunities. Raising a success count by splitting one proof or changing
notation would undermine the mission.

The five offline reproductions are algebraic special cases. The references
supply context, not a claim that the source states this exact special case.

| Domain | Algebraic test | Context |
|---|---|---|
| Control | Scalar one-step Lyapunov decrement | [Boyd](https://web.stanford.edu/class/ee363/notes/lq-lyap-notes.pdf) |
| Optimisation | Squared loss midpoint gap | [Boyd and Vandenberghe](https://web.stanford.edu/~boyd/cvxbook/) |
| Graphs | Triangle edge energy | [Spielman](https://cs-www.cs.yale.edu/homes/spielman/PAPERS/bull1557.pdf) |
| Signals | Two-sample Haar energy | [MIT OpenCourseWare](https://ocw.mit.edu/courses/18-327-wavelets-filter-banks-and-applications-spring-2003/ecc72430047edfe3b4121d333958cc13_Handout9.pdf) |
| Probability | Covariance correction to variance addition | [ProbabilityCourse](https://www.probabilitycourse.com/chapter6/6_1_2_sums_random_variables.php) |

The additional search in `build/benchmark/search.json` attempts to maximise
the integer k in

    2 z² ((x-y)² + (y-z)²) >= k z² (x-z)².

At k = 1 the difference is z²(x-2y+z)². At (2,0,-2) this vanishes
while z²(x-z)² is 64, so every larger real coefficient fails. This is
the elementary two-edge path estimate, deliberately excluded from discovery counts.

## Evidence

1. Query [arXiv](https://info.arxiv.org/help/api/user-manual.html) and
   [Crossref](https://www.crossref.org/documentation/retrieve-metadata/rest-api).
   [OpenAlex](https://help.openalex.org/api/authentication/) is opt-in. Use a
   free-only account. Store metadata locally and treat every field as untrusted.
   Search limits and provider-specific delays are in `literature.py`.
2. Rank open-question and limitation sentences. Deduplicate by normalised title.
   A low-cost model assesses tractability, value, hypotheses and formal fit.
   A reasoning model may decline or propose a structured certificate.
3. Each row is a signed integer weight followed by six coefficients in the
   basis x², y², z², xy, xz, yz. Each side has at most eight weighted squares.
   SymPy expands the difference, checks a positive sum-of-squares certificate,
   rejects a zero gap, tests 125 integer points and requires a saturation point
   with a positive right side. A successful grid scan alone proves nothing.
   An independent review prompt challenges usefulness, edge cases and correspondence.
4. Build the entire Lean file from the typed data. No arbitrary model-written
   Python, Lean tactics, compiler commands, TeX or shell are accepted. A second
   parser compares variable lists and both polynomial sides. Lean checks the
   named declaration against a separate expected type. Only propext,
   Classical.choice and Quot.sound are permitted. The trusted host checks
   subprocess results and requires [fresh replay](https://github.com/leanprover/lean4/blob/v4.37.0/src/LeanChecker.lean).
   Replay uses the same kernel. It is not a second independent kernel implementation.
   The pinned compiler, dependency cache, renderer and orchestrator form the trust base.
5. Require two providers, relevant prior-work records and an explicit AI
   comparison with uncertainty. The assessment is bounded by retrieved metadata.
   Missing evidence means archive. An equivalent paper may still be missed.
6. Rebuild from the saved specification in an empty directory before release,
   check proof, evidence binding and catalogue consistency, then update a dedicated
   GitHub Pages branch and immutable release tag. All public claims must retain
   their AI disclosure. Human and peer review are separate fields.

## Before expansion

Measure useful, non-equivalent results per subscription period including failures.
Add adversarial examples from known papers where a weaker statement is easy
to formalise or the candidate follows immediately by substitution. Require
the screening model to reject these before broadening the proof language.
Full-text, licence-aware theorem extraction and stronger equivalence retrieval
remain research work. Domain configuration alone cannot supply those abilities.

## Uniform multiplier specification · 18 December 2026

Freeze the following additional claim for every future three-variable
sum-of-squares certificate, including the private two-edge reproduction.
Given the same ordered pair of sides L and R as the main inequality,
for every real c > 1 there exist real x,y,z with L(x,y,z) < c R(x,y,z).
The proof should use the exact saturation witness from the certificate.
The claim concerns a common multiplier of the entire right side only.
Do not assert optimality of individual coefficients. Require a separate
type check and named axiom audit and include it in the replayed module.
The original five algebraic identities have no multiplier claim.
