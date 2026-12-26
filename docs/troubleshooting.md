# Troubleshooting

Start with `bin/oamd doctor`. It starts Lean inside the real sandbox, changes
nothing, and names what is missing. Its exit code is 0 for "Ready" and 1 for
"Not ready". Below are the messages OAMD prints, with what to do about each.

## Installation

### `Please install these first, then run bin/bootstrap again`

Install the listed programs. On Ubuntu: `sudo apt install git curl bubblewrap`.
For uv, see [its installation page](https://docs.astral.sh/uv/getting-started/installation/).

### `OAMD cannot check proofs here, because it finds no usable systemd user session`

`bin/bootstrap` stopped before the download. See
[No systemd user session](#no-systemd-user-session). To install all the same, for
example because you will check proofs from another terminal, run
`bin/bootstrap --anyway`.

### `OAMD is not set up yet`

Run `bin/bootstrap` in the `oamd` folder. It is safe to run it again, for example
after a lost connection. Finished downloads are kept.

### `Mathlib is not complete`

The download or the unpacking stopped early. The lines above this message say
why, for example a lost connection or a full disk. Run `bin/bootstrap` again.
Finished downloads are kept. If it stops at the same place, delete `lean/.lake`
and run it once more.

### `Please install elan`

`bin/bootstrap` can fetch the Lean installer by itself only on Ubuntu and Debian.
Elsewhere, [install elan](https://github.com/leanprover/elan) first.

### `dependency revision differs from manifest`

Something changed the libraries in `lean/.lake`. Delete that folder and run
`bin/bootstrap` again.

## Doctor says "Not ready"

### `pinned Lean and leanchecker unavailable. Run bin/bootstrap.`

The installation did not finish. Run `bin/bootstrap` again and read its last lines.

### `part of the installed Mathlib is missing`

The installation was interrupted, or something deleted files in `lean/.lake`. Run
`bin/bootstrap` again. Finished downloads are kept. If `doctor` still says this
afterwards, delete `lean/.lake` and run `bin/bootstrap` once more.

Until then, `recheck` still works for a study that does not need the missing files.

### No systemd user session

The message is `There is no usable systemd user session. Failed to connect to user
scope bus via local transport`, and then `No such file or directory` or
`No data available`. Lean runs inside your systemd user session, and this shell has
none. That is normal in a container and in a shell opened with `su` or `sudo`. Log
in to the computer directly, at the screen or over SSH.

The closed sandbox of a coding agent often has no such session either, even if the
computer runs systemd. Then run the check in your own terminal.

If you cannot, check a published study without OAMD. This needs only Python and
[Lean](https://lean-lang.org/install/):

```sh
git clone https://github.com/oamd-org/research.git ../oamd-research
cd ../oamd-research
python3 scripts/replay.py 10
```

The number is that of the study. This way compiles the same proofs and repeats them
in a fresh kernel, but without OAMD's own sandbox: nothing limits its time and memory
or keeps it off the network.

### `Lean is not installed, or 'lake' is not on your PATH`

`scripts/replay.py` in the research repository says this. If `bin/bootstrap` fetched
elan, `lake` is in the `oamd` folder. Run this there, then go on in the same terminal:

```sh
export PATH="$PWD/.cache/tools/usr/bin:$PATH"
```

### `Failed to connect to user scope bus via local transport: Operation not permitted` or `No usable temporary directory found`

Your coding agent runs its commands in a sandbox of its own. See
[When the agent's own sandbox gets in the way](coding-agents.md#when-the-agents-own-sandbox-gets-in-the-way).

### `prlimit: failed to execute /usr/bin/bwrap`

Install Bubblewrap: `sudo apt install bubblewrap`.

### `bwrap: Creating new namespace failed` or another message that begins with `bwrap:`

A system policy forbids the sandbox. OAMD never runs a proof without it. Ask
whoever manages the computer whether Bubblewrap may create user namespaces.

## Rechecking a study

### `FAIL: ... is not a study folder`

The path is wrong, or the studies are not there yet. Nothing was checked. Fetch
them from the `oamd` folder:

```sh
git clone https://github.com/oamd-org/research.git ../oamd-research
```

### `FAIL: missing file: SHA256SUMS`

You named the whole collection. Name one study inside it, such as
`../oamd-research/research/OAMD-2026-0003`.

### `FAIL: file differs from its manifest: ...`

The file is not the one the study lists. If you edited it, use a fresh copy. If
you did not, [tell us](https://github.com/oamd-org/research/issues/new/choose).

### `FAIL: unexpected file or folder: ...`

Something was added to the study folder, often a `.lake` folder from building the
proof there. Remove it or use a fresh copy.

### `FAIL: SHA256SUMS does not match the expected manifest digest`

The value after `--manifest-sha256` belongs to another study or another version.
Copy it again from the
[catalogue file](https://oamd-org.github.io/catalogue.json). If it is the right
value, your copy is not the published one.

### `FAIL: lean/... names other Lean or Mathlib versions than this copy of OAMD`

Each version of OAMD checks studies made with one version of Lean and Mathlib.
The [changelog](../CHANGELOG.md) says which.

### `NOT CHECKED: ... was stopped before it finished`

A time or memory limit was probably reached. A check needs about 3 GB of free
memory. Close other programs and try again. This says nothing about the study.

### `NOT CHECKED: part of the installed Mathlib is missing`

The study needs files of Mathlib that are not on this computer, usually because the
installation was interrupted. Run `bin/bootstrap` again. This says nothing about
the study.

### `FAIL: isolated check failed: lean (exit 1): Main.lean:...`

Lean rejected the proof. The message is shortened. To read all of it, run
`bin/oamd try-lean` with the same `Main.lean`.

If the message says `object file ... does not exist`, the proof imports a module
that is not part of this version of Mathlib. If it says `(exit 139): no output`,
Lean crashed. A damaged file of Mathlib can cause that, and `doctor` does not notice
it. Run `bin/bootstrap` again, which replaces every compiled file, and repeat the
check.

### It seems to hang

The last step repeats every proof, Mathlib's included. It takes two to ten
minutes or more and prints nothing while it works. In a terminal, a running clock
shows that it is alive. Ctrl-C stops it safely.

## Examples and the pipeline

### `could not be checked, because a tool was missing or was stopped`

Run `bin/oamd doctor`. The result is a draft, neither a pass nor a failure.

### `research requires qualification`

Research cycles are disabled until `bin/oamd qualify` succeeds on this computer
and for this version of the code. After an update, run it again.

### `Another OAMD command is using this data folder`

Only one command may write at a time. Wait for the other one to finish.
`study-list` and `rehearsal-list` work in the meantime.

### `no queued request for provider`

There is no task to claim. `bin/oamd pending` lists the open tasks.

### `awaiting supervised mailbox reply`

The pipeline has asked a question and waits for the answer. Take it with
`bin/oamd claim`, answer it, and hand it in with `bin/oamd complete`.

### `Invalid or unreadable worker configuration`

There is a mistake in `workers.toml`. The message says where the file is.
[This example](agents.md#change-the-arrangement-by-conversation) is complete.

## Still stuck?

[Open an issue](https://github.com/oamd-org/oamd/issues/new/choose) with the
command, its full output and the output of `bin/oamd doctor`. Remove your user
name from the paths if you prefer. Never include passwords, keys or private
research.
