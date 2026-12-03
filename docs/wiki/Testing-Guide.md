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
  The tests of piped and unflushable stdout start a real process, as only there is stdout block-buffered and
  flushed again at exit.
- **The schema:** `tests/unit/test_schema_differential.py` runs the kit's interpreter and `jsonschema` (a
  development dependency only) over one corpus of manifests. A new schema keyword needs a case that fails
  without it.

### Testing a clause of `charter-v1`

- **The conforming claimant:** `tests/unit/suite/builder.py` writes a module that meets the charter from string
  literals: `pyproject.toml`, scope record, surface snapshot, `src/` package and hand-written dist-info. No
  violating source is committed: a test patches a file by its path. A file a dist-info's `RECORD` lists must
  be written too: `importlib.metadata` drops the missing ones. `declaring(...)` adds requirements to the
  claimant's metadata and `installed(name, *files, requires=...)` writes another distribution into `site/`;
  `site/` is on `sys.path`, so every installed distribution of the test environment is seen beside them.
- **The harness:** `tests/unit/suite/harness.py`. `violates(clause, patch, fragment)` requires that clause's
  check to report the fragment and every other to stay clean. `passes(patch)` requires no finding at all, for
  what only looks like a violation and for known gaps, whose test names say what is missed.
- **Checks that import every module** are listed in the harness's `IMPORTING`: they run only for their own
  cases (`passes(patch, 6)`), since other clauses' patches hold code that must not run. They import
  in-process only after the import probe reported, so a patch that calls `os._exit` fails a check instead of
  ending the test run; a test of a hang lowers `charter._probe.TIMEOUT`. The probe is cached per root, so
  build each claimant in a new directory, as `findings` does.
- **The standard library:** `tests/unit/suite/stdlib-3.13.txt` holds 3.13's `sys.stdlib_module_names`.
  On a new Python, a test fails until clause 8's `OTHER_PYTHONS` holds every name it adds or drops.
  `also=(N,)` lets clause N report too, where two clauses see one thing (clause 5 reads a `print` that
  clause 7 sees on import). Clause 7's import half runs only with `imported=True`: most patches are
  snippets for a source check, never meant to run.
- **The snapshot:** the builder's `charter-surface.json` is byte for byte what the command writes, and
  `test_the_rendering_is_pinned_byte_for_byte` pins every form the rendering takes. CI runs it on each
  supported Python, so a version that renders differently fails it. A patch that changes an exported
  signature changes the surface too: let clause 2 report (`also=(2,)`) or patch the snapshot.
- **A new clause module** `src/charter/suite/test_clause_NN_*.py` keeps its check in a pure function returning
  findings, and gets an entry in the harness's `CHECKS` (a test fails without one). The builder must still pass.
- **End to end:** `tests/unit/suite/test_charter_v1.py` runs the real suite through `main()`. Its count of
  passed tests moves when the suite gains one.
- **The inventory:** `tests/unit/suite/test_inventory.py` pins the suite's test node ids, and fails on a
  `skip`, `xfail`, `importorskip` or parametrization in its source. A new or renamed test changes the list.
- **charter itself:** `tests/unit/suite/test_self.py` runs the harness's checks, clause 7's import half
  included, on this project, leaving clause 3 out until 1.0.0. After a meant change to `__all__` or an
  exported signature, run `uv run python -m charter.suite.surface` and commit `charter-surface.json`.
- **What is left to review:** a new known gap, pinned by a test, gets a line in
  [the review checklist](https://github.com/andronics/charter/blob/main/docs/charter-v1-review.md).

## Writing tests

- Every behaviour change needs a test that fails without it. A bug fix starts with the failing test.
- Assert outcomes (outputs, side effects, errors), not internal calls.
- Use placeholders for anything that looks real: `example.org`, `192.0.2.0/24`, fake tokens.
- Don't lower the coverage floor or skip a test to make CI pass.

Patterns used here:

- **Filesystem:** everything is written under `tmp_path`; the command is run from it with `monkeypatch.chdir`.
- **Environment:** `monkeypatch.setenv`, for example of `PYTEST_ADDOPTS`, to prove a run ignores it.
- **Time:** clause 7's import timeout is lowered with `monkeypatch.setattr` on `TIMEOUT`.
- **Failures that are hard to provoke:** patch the call that would fail, such as `Path.read_bytes`, or set
  `sys.executable` to a path that doesn't exist.
- **Imports:** a test that writes modules sets `sys.dont_write_bytecode`, so one test's `.pyc` can't answer
  for another's.
- **Warnings** are errors (`filterwarnings`).
- There are no integration tests yet.
