# Quick Start

From nothing to a working charter in a few minutes. Everything else is in [API Reference](API-Reference).

## Prerequisites

- For running from source: Python >= 3.13 and [uv](https://docs.astral.sh/uv/)
<!-- guidance: add what it talks to: accounts, API keys, other services. -->

## Install

```sh
uv add git+https://github.com/andronics/charter
```

## First run

```python
import charter
```

<!-- guidance: extend this into the first real task a user does, with the expected output. -->

## Run the claimed suites in CI

In a project that claims suites in `[tool.charter]` and has charter as a development dependency, add
`scripts/checks.d/90-project-charter.sh`. The file is the project's own; `scripts/checks.sh`, which CI's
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

- [API Reference](API-Reference): the public API
- [Troubleshooting](Troubleshooting) if something doesn't work
