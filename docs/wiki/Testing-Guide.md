# Testing Guide

## Running the tests

```sh
uv run pytest                                            # unit tests, with an 80% coverage floor
uv run pytest tests/unit/test_version.py --no-cov        # a subset, no coverage floor
RUN_INTEGRATION=1 uv run pytest -m integration --no-cov  # integration tests (real external systems), no coverage floor
```

CI runs the unit tests on every supported Python version, together with ruff, mypy (strict), the wiki checks and the manifest checks. All of them block a merge.

On a self-hosted runner (the `CI_RUNNER` variable) CI installs no system packages: the ones `contrib/system-packages.txt` lists for a job must already be installed. With `apt-get` they are checked with `dpkg-query`; without `apt-get` but with `pacman`, the `pacman-build:` and `pacman-runtime:` names are checked with `pacman -T`, and a list with apt names but no pacman names fails.

## Test layout

| Path | What goes there |
|---|---|
| `tests/unit/` | Fast and offline: no network, no real external systems. Most tests. |
| `tests/integration/` | Real dependencies, marked `@pytest.mark.integration`; skipped unless `RUN_INTEGRATION=1` |

No test builds, installs or downloads anything:

- **Fake distributions:** the `install` fixture (`tests/unit/conftest.py`) writes a `.dist-info` directory and
  package files under `tmp_path` and puts them on `sys.path`, where `importlib.metadata` finds their entry
  points. It removes the modules a test imported.
- **Fake claimants:** `claimant()` (`tests/unit/conftest.py`) writes a `pyproject.toml` with `[tool.charter]`,
  and any other files such as `tests/charter_fixtures.py`, into `tmp_path`.
- **Fake suites:** a definer is a fake distribution whose `charter.suites` entry point names a package of test
  modules given as source. `install(..., plugins=...)` adds `pytest11` entry points, to prove the run doesn't
  load them.
- **The command:** the `run` fixture calls `main()` in-process from the claimant's directory and returns the
  exit code, stdout and stderr. pytest runs inside the outer pytest (design record 0002, V11), so the run
  counts towards coverage. Each way a run could pass silently has a case in `tests/unit/test_runner.py`;
  what the command can't provoke (a deselection, `--co`) is in `tests/unit/test_tally.py`.
- **The schema:** `tests/unit/test_schema_differential.py` runs the kit's interpreter and `jsonschema` (a
  development dependency only) over one corpus of manifests. A new schema keyword needs a case that fails
  without it.

## Writing tests

- Every behaviour change needs a test that fails without it. A bug fix starts with the failing test.
- Assert outcomes (outputs, side effects, errors), not internal calls.
- Use placeholders for anything that looks real: `example.org`, `192.0.2.0/24`, fake tokens.
- Don't lower the coverage floor or skip a test to make CI pass.

<!-- guidance: project-specific patterns: how to fake the upstream API, time, the filesystem. -->
