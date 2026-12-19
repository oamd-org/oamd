# Contributing to the research harness

You can study a problem privately, reuse a proof or run the examples
without sending OAMD your work. Your own AI agent can handle setup and
testing using [START.md](START.md).

## Choose where to send feedback

| What you found | Where it belongs | Useful evidence |
|---|---|---|
| A problem with a mathematical claim or an earlier equivalent result | [Research collection](https://github.com/oamd-org/research/blob/main/CONTRIBUTING.md) | Version, theorem, counterexample or precise citation |
| A new derivation or formal proof | Research collection | Statement, assumptions, proof, comparison and reproducible project |
| A tool bug, test or documentation fix | This framework | Revision, expected behaviour, observed behaviour and a minimal example |

Check whether the relevant repository is accepting submissions first.
Keep private material local. Never include account information, credentials,
private study archives or transcripts in a public report.

## Example of a software report

A useful report might say “An internal link to a missing PDF passed
validation. In a temporary site put `<a href="missing.pdf">PDF</a>` in
`index.html` with no PDF. I expected the checker to reject that page.”
This illustrates the format. The existing
[link tests](tests/test_sitecheck.py) cover this failure.
For an actual report, give the revision and the observed output.

## Before proposing a change

Ask your agent to reproduce the issue with a small fixture, add a regression
test, make the smallest useful change and explain any effect on proof
checking, private data or publication. In a clean checkout with the
[setup prerequisites](README.md#local-setup-reference), run

```sh
export OAMD_DATA="$(mktemp -d)"
uv sync --locked
.venv/bin/python -m unittest tests.test_sitecheck
.venv/bin/python -m unittest discover
bin/oamd cycle --dry-run
```

Report blocked checks separately from successful ones. Include only
the source change, tests and relevant documentation. Leave the database,
local settings and build outputs out of the change. Never use a public
deployment to test a fix.
