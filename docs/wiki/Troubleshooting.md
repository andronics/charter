# Troubleshooting

## Diagnostics

The kit has no logger and no debug switch. What it does is on its two streams:

- **stdout:** pytest's report: the configuration file used (the kit's `pytest.ini`), the tests run, the
  tracebacks and a summary naming every non-pass.
- **stderr:** the kit's own lines, `error: ...` and `hint: ...`, or `charter: <suites>: every test passed`.

Keep both with `uv run python -m charter 2>&1`. `uv run python -m charter --version` says which kit ran.
pytest options such as `-v`, `-k` or `--pdb` can't be passed, and `PYTEST_ADDOPTS` is ignored.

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

Exit 1. The fixtures module raised, exited or skipped when imported. The message ends with its error. To see
the traceback, import it as the kit does: from its path, with the working directory taken off `sys.path` and
the project root put last. From the root:

```sh
uv run python -c "import importlib.util as u, os, sys; sys.path[:] = [p for p in sys.path if p] + [os.getcwd()]; s = u.spec_from_file_location('m', 'tests/charter_fixtures.py'); m = u.module_from_spec(s); sys.modules['m'] = m; s.loader.exec_module(m)"
```

`python tests/charter_fixtures.py` differs: it puts `tests/` first on `sys.path`, so an import of a sibling
module works there and fails in the kit, and a directory in `tests/` would stand in for an installed package.

### "tests/charter_fixtures.py: defines '...' with autouse: a role fixture runs only where asked for"

Exit 3. An autouse fixture would run around every test of every claimed suite. Drop `autouse=True`: a suite
asks for the fixtures its role needs by name.

### "tests/charter_fixtures.py: defines '...', a fixture pytest itself provides"

Exit 3. A fixture named `tmp_path`, `monkeypatch`, `capsys`, `caplog` or any other pytest provides would
replace pytest's for every suite's tests. Rename it.

### "python: assertions are off (-O or PYTHONOPTIMIZE): ..."

Exit 1. Python is stripping `assert` statements, so every check in a suite would pass without running. Unset
`PYTHONOPTIMIZE` and run without `-O`.

### "tests/charter_fixtures.py: defines '...': only fixtures are allowed, not hooks or plugins"

Exit 3. The module has a name starting with `pytest_` (a hook, or `pytest_plugins`) or a function marked
`@pytest.hookimpl`. It may supply fixtures only; a hook could hide failing tests. Move it out: the kit loads
nothing else of the project's pytest setup.

### "tests/charter_fixtures.py: defines '...', which is reserved for the kit's fixture"

Exit 3. `project_root`, `manifest`, `project` and `subject` come from the kit. Rename the attribute or the
fixture (`@pytest.fixture(name=...)` counts).

## Why a run failed

Exit 1, one line for each reason. `NODE` is a pytest node id, such as `test_x.py::test_y`, after the name of
the suite that holds it, such as `demo-v1: test_x.py::test_y`: two suites outside the project can share a
node id. When a suite also asked for a project that isn't installed, these lines come first and the run
exits 4 with the "subject: ..." error last.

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

A claimed suite has no tests, or its test files match neither `test_*.py` nor `*_test.py`. Report it to the
definer. Every subdirectory of a suite is searched, `build/`, `dist/` and dot-directories included.

### "NODE: not collected: it holds no test pytest will run" or "...: not collected: ..."

A test module or `Test*` class yielded no test: the class has an `__init__` or `__new__`, the module or class
sets `__test__ = False`, or a `test_*` name is a callable that isn't a function. pytest only warns, and a
suite's warning filter can hide that, so the kit fails it. The second form is pytest's collection warning
itself. Report it to the definer.

### "pytest: a plugin was registered while tests ran: ..."

Something, such as a fixture in `tests/charter_fixtures.py`, registered a pytest plugin during the run. A
plugin's hook could turn a failing report into a pass, so the run fails. Fixtures may not register plugins.

### "suite NAME: its directory, ..., can't be given to pytest: ..."

Exit 1. pytest reads `[` and `::` in a path argument as a test selection. The kit passes each suite's directory
relative to the working directory, so these characters in a directory the suite shares with the project
root are fine; in the rest of the path they are not. Install the environment under a path without them.

### "NODE: no passing call"

A collected test never passed its call, and no line above says why for that test: the run was cut short, by
`pytest.exit()` or a collection error for example.

### "NODE: outside every claimed suite"

pytest collected a test from outside every claimed suite's directory. A test file that is itself a symlink,
as uv's `link-mode=symlink` installs them, still belongs to its suite. Report it: this is a bug in the kit.

### "pytest: ended early: Exit: ..."

Something called `pytest.exit()`, in a test, a fixture or its teardown, ending the session. pytest reports
the exit code it was given, 0 included, so the kit fails it whatever that code.

### "pytest: exited N"

pytest's own exit code wasn't 0. With a reason above, that is its cause; alone, read pytest's report. 3 is
an internal error, such as a test module calling `sys.exit()` on import. It isn't printed for exit 1 when a
failed test is already listed.

## What `charter-v1` finds

A failed clause lists each place as `path:line: clause N: <why>`.

### "...: clause 1: no such file: [tool.charter] record names the scope record"

Write the scope record, or correct `record`: it is a file's path from the project root.

### "...: clause 1: setup ..."

A `setup` entry doesn't name a function of the module. The rest of the line is one of the messages under
[What the suite can't read](#what-the-suite-cant-read). The path is `pyproject.toml`; the line is always 1.

### "...: clause 2: no `__all__`: list the public names"

Every module declares its surface in `__all__` in its package's `__init__.py`, as a list or tuple of the
names it exports.

### "...: clause 2: `__all__` lists '...', which PACKAGE lacks" (or "... more than once", "holds a ...", "is a ...")

`__all__` names something the package doesn't have, or lists a name twice, or holds something other than a
str, or isn't a list or tuple. A submodule listed there is imported, as `from package import *` would; "importing it raised" means it
failed to. "looking it up
raised" or "reading `__all__` raised" means a module `__getattr__` raised: the error follows.

### "...charter-surface.json:1: clause 2: no snapshot of the surface: ..."

Run `uv run python -m charter.suite.surface` in the project and commit `charter-surface.json`.

### "...charter-surface.json:1: clause 2: `NAME` is exported but not in the snapshot" (or "... in the snapshot but not exported", "`NAME.def`: the snapshot has ..., the source ...")

The surface changed since the snapshot was written. If the change is meant, run `uv run python -m
charter.suite.surface` and commit the file with it; a name removed or changed is breaking (clause 3), a name
added isn't. If it isn't meant, undo it. "the snapshot is not JSON" or "a JSON list" means the file was
edited by hand: write it again.

### "...: clause 2: `NAME`: no annotation on ..."

Annotate every parameter and the return of what the module exports, dunder methods included (`-> None`
where nothing is returned). `self`, `cls` and `__init__`'s return need none.

### "...: clause 2: `NAME`: reading what it is raised ..."

Something exported raised when the suite asked what it is: its `__wrapped__`, `__class__` or metaclass. The
error follows.

### "surface: ... not written" (from `python -m charter.suite.surface`)

The lines above it are clause 2's problems with `__all__`; fix them and run it again. "subject: importing
...: ..." means the package raised or exited on import. "surface: unexpected ..." is any other failure, such
as the file not being writable: the message ends with the error. Fix it and run the command again.

### "...charter-surface.json:1: clause 2: the snapshot cannot be read: ..."

The file is there but couldn't be opened. The message ends with the system's reason, such as permissions.

### "...: clause 3: version '...' is below 1.0.0: ..." or "... is not SemVer: ..."

A released module starts at 1.0.0 and has a three-part version; only exactly `0.0.0` passes before that.
Ask release-please for the first release with a `Release-As: 1.0.0` commit footer.

### "...: clause 3: [project] version is '...' but the installed distribution's is '...': ..."

The installed metadata is stale, or the build writes another version. Run `uv sync` (`--reinstall-package
NAME` if it stays).

### "...: clause 3: the installed distribution has no version: ..."

Its metadata is broken. Reinstall it with `uv sync --reinstall-package NAME`.

### "...: clause 4: `os....` outside a setup function; ..."

The environment is imported or read outside a `setup` function's body. Take the value or the mapping as a
parameter of a setup function (`resolve(environ=None)`) and read it in the body: a default such as
`environ=os.environ` runs at import, so it is outside. Move `from os import environ` into the body too, or
`import os`. If the function should be exempt, list it in `setup`; a helper it calls is not.

### "...: clause 5: `print`: ..."

Log through `logging.getLogger(__name__)`. Output that is the module's job belongs in a listed setup function.

### "...: clause 5: `...` outside a setup function; ..." or "...: clause 5: sets `...` outside ..."

Leave handlers, levels, formats and propagation to the application, or move the code into a listed setup
function that exists to configure them. Importing `basicConfig`, `disable`, `dictConfig` or `fileConfig` by
name is found too: import it in the setup function's body. The suite can't tell a logger from another
object, so a `setLevel` method, or a `handlers` or `propagate` attribute of something other than `self`, is
found too: rename it. `self.handlers` and `self.propagate` are found only in a class with `logging.Logger`
as a base.

### "...: clause 5: `logging....` outside ..." or "...: `getLogger...` ... outside ..."

The call goes to the root logger, or to a logger that isn't the module's, so the application can't tell the
record is yours. Use `_LOGGER = logging.getLogger(__name__)`, or a child of it. A setup function may use any
logger.

### "...: clause 5: declares `opentelemetry-...`: ..."

`Requires-Dist` names the OpenTelemetry SDK, an SDK extension or an exporter, in an extra too. Depend on
`opentelemetry-api` and leave the SDK and exporter to the application.

### "...: clause 5: imports `opentelemetry.sdk`: ..." (or `opentelemetry.exporter`)

Use the OpenTelemetry API only; the application picks the SDK and exporter. Setup functions are not exempt.

### "...: clause 6: cannot be imported, so its errors aren't checked: ..." (or "cannot be read once imported")

The suite imports every module but `__main__`. The message ends with what it raised. Install every extra
(`uv sync --all-extras`). A script kept inside the package fails too: make it importable, or move it out. A
module for another platform passes when its import raises `ModuleNotFoundError` for a module only another
platform builds (`import msvcrt`); an optional module a build may leave out (`_sqlite3`, `_tkinter`,
`readline`) fails: guard it, or install a Python that has it.

### "...: clause 6: no module is imported to check its errors: ..." (or "subject: PACKAGE isn't imported: ...")

Clause 7's new process imports every module first, and nothing is imported in the runner's process unless it
reported: the rest of the message says how it ended (`os._exit`, a crash, past 60 seconds). Clause 7's own
findings name the module. Fix that; the subject and clause 6 are then checked.

### "suite NAME: the parent of PACKAGE isn't imported: ..." or "tests/charter_fixtures.py: isn't imported: ..."

The same gate, for a suite's parent packages and the fixtures module: a new process imported them first and
ended before its report (`os._exit`, a crash) or ran past 60 seconds, so the runner didn't import them. Run
`python -c "import PACKAGE"` (or the fixtures file) to see what it does; nothing may end the process on
import.

### "...: clause 6: `...` is one of N base exceptions (...): ..."

Give the module one base exception and derive each of those named from it.

### "...: clause 6: the base exception `...` isn't exported: ..."

Add the class's own name to the package's `__all__` and import it there under that name. An alias doesn't count.

### "...: clause 6: `...` has no category: ..." (or "category is ...")

Set `category` on the class, or on a base of it, to one of the five strings. A property or an attribute set
in `__init__` doesn't count: the suite reads the class and builds no instance.

### "...: clause 6: `class ...` inside a function derives from `...`: ..."

Move the class to module or class level, where it can be found and checked. Any exception base counts,
another package's included.

### "...: clause 6: `...` in \_\_main\_\_ doesn't derive from the module's base exception, ..."

Derive it from the base, which it imports. A `__main__` class can't be exported, so it can't be the base.

### "...: clause 6: `...` in \_\_main\_\_ category can't be read from \_\_main\_\_: ..."

`__main__` is never imported: write the category as a string in the class, or inherit it.

### "...: clause 8: imports `...`, from `...`: not the standard library or a declared dependency"

The distributions named provide that import, and none is declared: often one another dependency brings.
Add the one you use to `[project] dependencies` and name it, with its reason, in the scope record; then
`uv sync`. A development dependency group doesn't count. For an import only annotations need, put it under
`if TYPE_CHECKING:`.

### "...: clause 8: imports `...`: no installed distribution provides it"

Nothing installed provides the name. Declare and install the dependency. If the message goes on to name
declared dependencies that can't be read, one of them may provide it, and each answers only to its own
name. One "declared but not installed" was left out by an extra or a marker: install it
(`uv sync --all-extras`) and its import names are read. One "installed, but naming nothing the suite
reads" is usually an editable install through a finder the suite doesn't know: install it as a wheel
where the suite runs, or import it by its distribution's name. For a package beside `tests` or
`scripts` at an editable repository root, give it an `__init__.py`.

### "...: clause 8: declares `...`, which isn't installed: ..."

A requirement without a marker isn't installed, so its import names and its own dependencies can't be read.
Run `uv sync`.

### "...: clause 8: `...` depends back on `...`: A -> B -> ..."

A declared dependency requires the module, directly or through the chain shown, so the two are one release.
Move what both need below them both. A requirement only an extra brings (`; extra == "..."`) is followed
only when the requirement leading to it asks for that extra (`middle[plugins]`).

### "...: clause 8: imports `...`: nothing depends at run time on a kit" (or "a suite")

`charter` and every suite package are development dependencies only. Meet a contract by shape, without
importing it, or use what you need under `if TYPE_CHECKING:`.

### "...: clause 8: declares `...`, a kit: ..." (or "which publishes a suite and ...")

Move the requirement out of `[project] dependencies` into a development dependency group. A definer whose
suite needs it may put it in an extra. A distribution that publishes a suite may stay where the module
imports its code at run time (not only under `TYPE_CHECKING`).

### "...: clause 8: imports `...`, its own suite: only the suite may"

The module imports its own suite. Move what both need into the module and have the suite import it.

### "...: clause 7: importing MODULE raised ..." (or "warned ...", "started a thread ...", "changed the root logger: ...", "replaced sys.stdout or sys.stderr")

Importing that module did work: every module but `__main__` is imported, including one nothing imports. Move
the work into a function the application calls, a listed setup function for configuration. A module that
raises without its environment reads it at import: clause 7's process has none. A warning is reported
whatever its category when it is attributed to one of the package's files: a dependency's own warning
doesn't count, but one it gives with `stacklevel` pointing at your import does, as does one your module gives
with a `stacklevel` past its own frame. The package's own files are compiled afresh, so a `SyntaxWarning` (an invalid escape such as `"\d"`: use a raw string) is found whatever the
bytecode cache holds.

### "...: clause 7: importing wrote to stdout: ..." or "importing wrote to stderr: ..."

Something printed or logged during import, or in an exit hook it left (`weakref.finalize`, `atexit`): the
text is quoted. Python's last-resort handler writes a warning-level log record to stderr when the root
logger has no handler, so a module logging at import is found here.

### "...: clause 7: importing every module ended before its report, exit code N: ..." (or "the import exited N", "did not end within 60 s")

A module called `os._exit`, crashed or never finished on import (the message ends "while importing
MODULE"), or an exit hook changed the exit code or never ended. A thread that isn't a daemon, left running,
is reported as "started a thread" and isn't waited for. Nothing may start on import.

### "...: clause 7: no new Python process to import in: ..."

`sys.executable` couldn't be started. Run the suite with a Python that can start itself.

### "...: clause 7: `__del__`: ..."

The source spells `__del__`: a method, an assignment to it, or `setattr` with that string. Release the
resource in an explicit stop, or make the class a context manager.

### "...: clause 7: imports atexit: ..."

Nothing is released in an exit hook, setup functions included. Have the application call an explicit stop.

## What the suite can't read

The charter-v1 suite reads the claimant's source and its `setup` entries. These messages fail a test. A
`setup` entry that fails exempts nothing, so clauses 4 and 5 may report its body as well:

### "PACKAGE: no installed package"

The project's package could no longer be found when the suite looked for its source. Run `uv sync`.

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
