# Quick Start

For a module's author: from a package to a passing `charter-v1` claim. Everything else is in
[API Reference](API-Reference).

## Prerequisites

- Python >= 3.13 and [uv](https://docs.astral.sh/uv/)
- git, and access to GitHub to fetch the kit
- Your module as an installable package: a `[project] name` in `pyproject.toml` whose import name matches it
  (`atomic-write` is imported as `atomic_write`), with an `__init__.py`
- A version that is exactly `0.0.0` until the first release, or at least `1.0.0`. `uv init` writes `0.1.0`,
  which fails clause 3: change it

No account, key or running service is needed.

## Install

Add the kit as a development dependency in `pyproject.toml`, pinned to a git tag or a commit, never to a
branch, so that the checks change only when you move the pin:

```toml
[dependency-groups]
dev = ["charter @ git+https://github.com/andronics/charter@<tag or commit>"]
```

```sh
uv sync
```

Use a `vX.Y.Z` tag from [Releases](https://github.com/andronics/charter/releases) when there is one, otherwise
a full commit hash. Install it from the git URL, not by name from PyPI, and see
[Security](Security#dependency-update-bots) before merging an automated update. It must stay a development
dependency: clause 8 fails a module that imports it, or requires it outside an extra.

## First run

1. Claim the charter in `pyproject.toml`:

   ```toml
   [tool.charter]
   contracts = ["charter-v1"]
   record = "docs/design/0001-scope.md"
   setup = []  # setup functions, such as "atomic_write:configure"
   ```

2. Write the scope record at that path: the module's single reason to change, what it owns, what it doesn't,
   its setup functions, and each third-party dependency with its reason. A *setup function* is a public
   function the application calls to read or change process-wide state; only there may a module read the
   environment or configure logging. The suite checks that the file exists; a reviewer checks what it says.

3. Declare the public surface in the package's `__init__.py`:

   ```python
   """Write a file atomically."""

   import os
   import tempfile
   from pathlib import Path

   __all__ = ["write_atomic"]


   def write_atomic(path: Path, data: bytes) -> None:
       """Replace `path` with `data`, or leave it as it was."""
       handle, temporary = tempfile.mkstemp(dir=path.parent)
       try:
           with os.fdopen(handle, "wb") as file:
               file.write(data)
           os.replace(temporary, path)
       except BaseException:
           Path(temporary).unlink(missing_ok=True)
           raise
   ```

4. Write the surface snapshot, and commit `charter-surface.json`:

   ```console
   $ uv run python -m charter.suite.surface
   charter: wrote charter-surface.json: 1 exported names
   ```

   Run it again whenever you mean to change the surface. Removing or changing a name is a breaking change.

5. Run the claimed suites:

   ```console
   $ uv run python -m charter
   ...
   ============================== 14 passed in 0.11s ==============================
   charter: charter-v1: every test passed
   ```

   The count and the time vary. A failed check names each place as `path:line: clause N: <why>`:
   [Troubleshooting](Troubleshooting) says what to do about each.

If the module has extras, install them all first (`uv sync --all-extras`), so that clause 6 can import every
module and clause 8 can read every dependency.

## Run the claimed suites in CI

Run `uv run --locked python -m charter` as a step of any CI job that has uv and the project checked out; add
`--all-extras` after `--locked` if the module has extras.

In a project rendered from the Python project template, add
`scripts/checks.d/90-project-charter.sh` instead. The file is the project's own; `scripts/checks.sh`, which CI's
`checks` job runs, picks it up. It prints one line on a pass and the whole run on a failure:

```sh
#!/bin/sh
# Runs the suites [tool.charter] claims. Quiet on a pass: one line.
set -eu
cd "$(dirname "$0")/../.."

if out=$(uv run --locked python -m charter 2>&1); then
    echo "90-project-charter OK"
else
    status=$?
    printf '%s\n' "$out"
    exit "$status"
fi
```

Its limits:

- It runs on one Python version, the one `uv` picks in that job, not the test job's matrix.
- The `checks` job installs none of the packages in `contrib/system-packages.txt`. If a dependency needs one to
  build or import, this check fails there.
- It runs on every local `scripts/checks.sh` too, where `uv` first syncs the environment, which can download
  packages. It fails if `uv.lock` is out of date.

## Next steps

- [API Reference](API-Reference): the command, the manifest and what each clause's check sees
- [FAQ](Frequently-Asked-Questions)
- [Troubleshooting](Troubleshooting) if something doesn't work
