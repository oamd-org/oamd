# Contributing to OAMD

Thank you for helping. The most useful things are a clear report of something
that does not work, and a small fix with a test. You do not have to share your
own research with us.

## Choose where to send feedback

| What you found | Where it belongs | Useful evidence |
|:--|:--|:--|
| A problem with a mathematical claim or an earlier equivalent result | [The research repository](https://github.com/oamd-org/research/issues/new/choose) | Version, theorem, counterexample or precise citation |
| A new derivation or formal proof | Not open yet. Describe it in [an issue](https://github.com/oamd-org/research/issues/new/choose) | Statement, assumptions, proof, comparison and reproducible project |
| A tool bug, test or documentation fix | [This framework](https://github.com/oamd-org/oamd/issues/new/choose) | Revision, expected behaviour, observed behaviour and a minimal example |
| A security problem | [A private report](SECURITY.md) | What an attacker could do, and how |

Keep private material local. Never include account information, credentials,
private study archives or transcripts in a public report. Everybody taking part
follows the [code of conduct](CODE_OF_CONDUCT.md).

## Before proposing a change

Open an issue first if the change is large. For a fix, add a test that fails
without it, keep the change small, and say whether it affects proof checking,
private data or publication. An AI agent may help. Read what it wrote before you
send it.

In a clean checkout with the [required tools](README.md#quick-start), run

```sh
export OAMD_DATA="$(mktemp -d)"
uv sync --locked
.venv/bin/python -m unittest tests.test_sitecheck
.venv/bin/python -m unittest discover
uvx ruff@0.17.8 check .
bin/oamd cycle --dry-run
```

If you already have an installed copy of OAMD, copy its `lean/.lake` folder into
the new checkout before you run `bin/bootstrap`. Then only the differences are
downloaded.

Everything except the last command works without Lean and takes a minute
or two.
GitHub runs the same tests for every pull request. If you change a picture in
`docs/images`, edit `make.py` there and run `python3 docs/images/make.py`.

Report blocked checks separately from successful ones. Include only
the source change, tests and relevant documentation. Leave the database,
local settings and build outputs out of the change. Never use a public
deployment to test a fix.
