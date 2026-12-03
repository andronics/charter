# Troubleshooting

## Diagnostics

<!-- guidance: how a user sees what the library is doing: its logger names, and any debug switches. -->

## Common problems

`python -m charter` prints each problem to stderr as `error: <what failed>: <why>`, with a `hint:` line where
there is a fix; pytest's own report, above them on stdout, has the tracebacks. The exit code says which kind
of problem it is: see [API Reference](API-Reference).

### "command line: ..."

Exit 2. The command takes no flag but `--help` and `--version`, and no argument: what it runs comes from
`[tool.charter]` alone.

### "charter: interrupted"

Exit 130: Ctrl-C, or a test or imported module that raised `KeyboardInterrupt` itself.

### "charter: unexpected ...: ..."

Exit 1. The kit failed in a way it doesn't expect, or something it ran raised past it. This is a bug in the
kit, or in what the message names: report it.

### "project root: no pyproject.toml in ... or above"

Run from inside the project.

### "...: cannot be read: ..."

`pyproject.toml` couldn't be opened. The message ends with the system's reason, such as permissions.

### "...: not valid TOML: ..."

`pyproject.toml` can't be parsed, or isn't UTF-8. The message ends with the parser's reason.

### "...: no [tool.charter] table"

The project claims nothing. Add the table: see [API Reference](API-Reference).

### "...: [tool.charter]: ..."

The table breaks the schema. Each problem starts with the JSON Pointer of the value, such as `/contracts/0`:
"is not of type ...", "'record' is required" (a `charter-vN` claim needs one), "has fewer than 1 items",
"has the same item twice", "is shorter than 1", "... does not match ..." or "is not allowed" (an unknown key).

### "record '...': not a path inside ..." or "record '...': not a usable path: ..."

`record` leads out of the project, perhaps through `..` or a symlink, names the root itself, or isn't a path
at all. Keep the scope record in the repository.

### "suite NAME: no installed distribution offers it"

Add the distribution that defines the contract to the dev dependencies and run `uv sync`.

### "suite NAME: offered by more than one distribution: ..."

Uninstall all but one of those named.

### "suite NAME: entry point '...' does not name a package" or "'...' is not a package in one directory"

The definer's `charter.suites` value must be a dotted package name, without `:attribute`, and not a module or
a namespace package split over directories. Report it to the definer.

### "suite NAME: no package '...'"

The entry point names a package that isn't there. Run `uv sync`; if it persists, report it to the definer.

### "suite NAME: importing the parent of ...: ..."

The package that holds the suite raised, exited or skipped on import. The message ends with its error; for a project that
publishes its own suite, that is its own package.

### "...: no [project] name"

Add `name` under `[project]` in `pyproject.toml`.

### "subject: '...' is a standard library name"

The project is named after a standard library module, which would answer in its place. Rename the project and
its package.

### "subject: no installed package '...'" or "subject: no installed distribution '...'"

Run `uv sync`. The package's import name must be the project's name, lower-cased, with `-`, `_` and `.` as
`_`: `foo-bar` is imported as `foo_bar`. It must be a regular package, with an `__init__.py`: a bare
directory or a single module doesn't count.

### "schema: unsupported keyword ..." (or "dialect", "type", "pattern")

The kit's own schema uses something its interpreter doesn't implement. This is a bug in the kit: report it.

### "tests/charter_fixtures.py: importing it: ..."

Exit 1. The fixtures module raised, exited or skipped when imported. The message ends with its error; run it
with `uv run python tests/charter_fixtures.py` to see the traceback.

### "tests/charter_fixtures.py: defines '...': only fixtures are allowed, not hooks or plugins"

Exit 3. The module has a name starting with `pytest_` (a hook, or `pytest_plugins`) or a function marked
`@pytest.hookimpl`. It may supply fixtures only; a hook could hide failing tests. Move it out: the kit loads
nothing else of the project's pytest setup.

### "tests/charter_fixtures.py: defines '...', which is reserved for the kit's fixture"

Exit 3. `project_root`, `manifest`, `project` and `subject` come from the kit. Rename the attribute or the
fixture (`@pytest.fixture(name=...)` counts).

## Why a run failed

Exit 1, one line for each reason. `NODE` is a pytest node id, such as `test_x.py::test_y`.

### "NODE: failed in call" (or "in setup", "in teardown"), "NODE: skipped in ..."

The test failed, errored or skipped. pytest's summary names it, and the traceback is above it. A role fixture
missing from `tests/charter_fixtures.py` shows as "failed in setup", with pytest's "fixture '...' not found".
"subject: importing PACKAGE: ...", in a test's traceback, means the project's package failed to import. A
skip fails the run too: a suite has no optional tests.

### "NODE: failed while collecting" or "NODE: skipped while collecting"

A test module couldn't be imported, or skipped itself whole with a module-level `pytest.skip` or
`pytest.importorskip`. pytest exits 0 on the second; the kit doesn't.

### "NODE: xfail or xpass"

A test marked `xfail` failed as expected, or passed with `strict=False`. Either way it wasn't a pass. One
marked plain `xfail` that passes is "failed in call": the kit sets `xfail_strict`.

### "NODE: deselected"

Something deselected the test. The kit ignores `-k`, `-m` and `PYTEST_ADDOPTS`, so this is a plugin or hook
the suite brought.

### "NAME: collected nothing"

A claimed suite has no tests, or its test files don't match `test_*.py`. Report it to the definer.

### "NODE: no passing call"

A collected test never passed its call: the run was cut short, by `pytest.exit()` for example.

### "NODE: outside every claimed suite"

pytest collected a test from outside every claimed suite's directory. Report it: this is a bug in the kit.

### "pytest: exited N"

pytest's own exit code wasn't 0. With a reason above, that is its cause; alone, read pytest's report. 3 is
an internal error, such as a test module calling `sys.exit()` on import.

## What the suite can't read

The charter-v1 suite reads the claimant's source and its `setup` entries. These messages fail a test:

### "PACKAGE: no Python source under ..."

The package directory has no `.py` file outside its own suite subpackages. Check that the project's name
matches its package.

### "....py: unreadable source: ..." or "....py: not valid Python: ..."

A file in the package, or a directory on the way to it, can't be read or doesn't parse with this Python. The
message ends with the reason. Fix or remove the file: the suite checks every `.py` under the package, imported
or not, through directory symlinks.

### "'...': a setup function is named package.module:qualified.name"

A `setup` entry lacks the `:` or either side of it. Write it as `settings:Settings.resolve`.

### "'...': \_\_main\_\_ is read, never imported, so it has no setup function"

Move the function out of `__main__.py` into a module and list it there.

### "'...': cannot import ...: ..."

The module the entry names raised, exited or skipped on import. The message ends with its error.

### "'...': ... has no attribute '...'" or "'...': looking up '...' on ... raised ..."

The entry names something that isn't there, or a `__getattr__` raised while looking for it. Check the
spelling against the code.

### "'...': not a function but ..." or "'...': a lambda has no body to exempt; use def"

A setup function is a `def`: a function, method, classmethod, staticmethod or property getter. Not a class,
an instance or a lambda.

### "'...': the def at ...:N is hidden by a decorator without functools.wraps"

A decorator replaced the function with its own wrapper, so the suite can't tell which body to exempt. Add
`@functools.wraps(function)` to the wrapper.

### "'...': wrapper loop when unwrapping ..." or "'...': more than 100 wrappers"

The function's `__wrapped__` chain loops or doesn't end. Fix the decorator that sets it.

### "'...': defined outside the package's source, in ..."

The entry names a function from another package, such as one re-exported from the standard library. Only
the module's own functions can be setup functions.

### "'...': no def NAME at ...:N"

The source changed after the module was imported, so the function's line no longer matches. Run again.
