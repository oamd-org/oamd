# Security

## Report a problem privately

Use GitHub's private reporting: open the
[Security tab](https://github.com/oamd-org/oamd/security) of this repository and
choose **Report a vulnerability**. Only the maintainers can see the report.
Please do not open a public issue for it.

Tell us what an attacker could do, which version you used and the smallest
example you have. This is a small project. We cannot promise a reply time or a
reward.

## What counts

OAMD runs proofs written by strangers, so these matter most:

- a study that escapes the sandbox, reaches the network or reads your files
- a study that gets `PASS` although Lean did not accept its main results, or
  although it uses an extra axiom or a missing proof
- text in a study that makes the terminal show a false answer
- a changed file that the check does not notice

A mistake in the mathematics of a study is not a security problem. Report it in
the [research repository](https://github.com/oamd-org/research/issues/new/choose).

## Supported versions

Only the latest version receives fixes.

## What OAMD does not protect against

- Your coding agent runs with the rights you give it. OAMD does not confine it.
- The sandbox relies on Linux, systemd and Bubblewrap. A flaw in those affects
  OAMD too. Keep your system up to date.
- `SHA256SUMS` travels with a study, so on its own it does not prove where the
  study came from. [Compare it with the website](docs/recheck.md#confirm-you-have-the-published-files).
