# Glossary

**Agent.** A program that uses an AI model to read files, run commands and write
code, such as Claude Code or Codex. You bring your own.

**`Audit.lean`.** The file that states the main results of a study a second time.
Read it to see exactly what was proved without reading the proofs.

**Axiom.** A statement accepted without proof. Lean's standard axioms are
`propext`, `Classical.choice` and `Quot.sound`. OAMD rejects a proof that uses
any other.

**Blocked, or not checked.** Lean or the sandbox could not run or was stopped, or
part of Mathlib is missing on this computer. This says nothing about the proof. It
is never reported as a pass or a failure.

**Candidate discovery.** A published study in which we found no earlier proof of
the part that may be new. A search can miss things, so it may still be known. Its
novelty is not established.

**Digest.** A short fingerprint of a file, here always SHA-256. If one byte of the
file changes, the digest changes.

**Fresh kernel replay.** A second check of the finished proofs by `leanchecker`, a
separate Lean program. It starts with an empty memory and repeats every proof,
Mathlib's included.

**Kernel.** The small part of Lean that decides whether a proof is correct. The
rest of Lean only helps to write proofs.

**Lean.** A programming language in which statements and proofs can be written so
that a computer checks every step. See [lean-lang.org](https://lean-lang.org).

**`Main.lean`.** The file with the definitions, theorems and proofs of a study.

**Mathlib.** The large community library of mathematics written in Lean.

**Pinned.** Fixed to one exact version, so that everybody checks the same thing.

**Principal investigator, or PI.** Whoever chooses the question and is responsible
for the evidence. Here it is usually your main agent session.

**Record.** The database and files in your data folder: tasks, answers, attempts,
proofs and logs, including what failed.

**Review.** A reading by a separate AI session that has not seen the author's
reasoning. It is not human review and not peer review.

**Sandbox.** A closed environment for running a proof check. It has no network and
no access to your files, and it limits time and memory.

**`SHA256SUMS`.** The list of all files in a study with their digests.

**`sorry`.** The word that stands for a missing proof in Lean. A study that
contains one is rejected.

**Study.** One result with its written proof, Lean proof, comparison with earlier
work and verification records, in one folder.

**`theorem_mapping.md`.** The file that says which claims in the text Lean checks
and which it does not.

**Verified note.** A published study whose main theorems Lean accepts, but for
which we claim no discovery. The result is known, routine, or may well have
appeared before.
