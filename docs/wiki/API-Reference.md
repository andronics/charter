# API Reference

## Public API

The kit's interface is the two commands below. Three names are exported from `charter`, so that a suite can
annotate its fixtures; importing it loads neither pytest nor the suite. The kit is built to
[design record 0002](https://github.com/andronics/charter/blob/main/docs/design/0002-python-kit.md).

| Name | What it is |
|---|---|
| `CharterError` | The base of every error the kit raises. `category` (a class attribute) is `invalid`, `not_found`, `conflict` or `failed`; `hint` is how to fix it, or `None`. The message reads `<what failed>: <why>` |
| `Manifest` | A claimant's validated `[tool.charter]` table, as a frozen record: `contracts` (tuple of identifiers), `record` (str, or `None`) and `setup` (tuple of references, empty by default) |
| `Project` | The claimant as installed, as a frozen record: `distribution` (`importlib.metadata.Distribution`), `package` (its import name) and `suite_packages` (the suites it publishes itself) |

```python
from charter import Manifest


def claims_charter(manifest: Manifest) -> bool:
    return any(contract.startswith("charter-v") for contract in manifest.contracts)
```

## The command

```sh
uv run python -m charter            # run every suite the manifest claims
uv run python -m charter --version  # charter <kit version>
uv run python -m charter --help
```

It takes no other flag and no argument: the manifest is its only input, so no invocation runs less than is
claimed. It finds the project from the working directory up, reads `[tool.charter]`, finds each claimed suite
and runs them all in one pytest call that reads none of the project's pytest configuration, conftest files,
plugins or `PYTEST_ADDOPTS`/`PYTEST_PLUGINS`. pytest's report goes to stdout; the kit's own lines go to
stderr as `error: <what failed>: <why>`, with a `hint:` line where there is a fix, and end with
`charter: <suites>: every test passed` on a pass.

A run passes only when every collected test of every claimed suite passed. A failure, error, skip (a
module-level `pytest.skip` or `importorskip` included), xfail, xpass, deselected test, suite that collects
nothing, test that never reports a passing call or `pytest.exit()` fails it, whatever pytest's own exit code.
Every subdirectory of a suite is collected, and a test module or `Test*` class that yields no test (an
`__init__`, `__test__ = False`) fails the run. A suite directory whose path, relative to the working
directory, holds `[` or `::` is refused (exit 1): pytest would read it as a test selection. Python run with `-O` or `PYTHONOPTIMIZE`, which strips `assert`,
is refused (exit 1).

| Code | When |
|---|---|
| 0 | Every claimed suite ran and every collected test passed |
| 1 | Anything else fails the verdict, collection errors included; `tests/charter_fixtures.py` or a suite's parent package fails on import; the kit failed unexpectedly |
| 2 | An unknown flag or an argument |
| 3 | No `[tool.charter]`; a manifest the schema rejects; `record` outside the root; a suite entry point that isn't a package; a reserved name or a hook in `tests/charter_fixtures.py`; `pyproject.toml` that isn't valid TOML or has no `[project] name` where one is needed |
| 4 | No `pyproject.toml` up to `/`; a claimed suite not installed; the project's package or distribution not found |
| 5 | Two installed distributions offer the same suite |
| 130 | Interrupted (Ctrl-C) |

## The surface snapshot

```sh
uv run python -m charter.suite.surface   # write charter-surface.json at the project root
```

Clause 2 of `charter-v1` compares the package's surface with `charter-surface.json`, which the project
commits. The command writes it: run it from anywhere in the project after a change to the surface is meant,
and commit the file with the change; removing or changing a name is breaking (clause 3). It takes no
argument but `--help`. It finds the root and package as `python -m charter` does, imports the package and
writes nothing, exiting 1, when `__all__` has a problem or the package fails to import; 2, 3 and 4 are as
above.

Each name in `__all__` maps to an entry, read from the package's source with `ast.unparse`, so the file is
the same on every Python the kit supports:

| The name is | Its entry |
|---|---|
| A function defined in the package, or a bound method of one | `kind` `function` (`method` for a bound method, whose function is read); `def`: its `def` line, decorators included, without the body; and `overloads`, the `@overload` defs beside it in order, when there are any |
| A class defined in the package | `kind` `class`; `def`, its `class` line, decorators included; `attributes`, each public or dunder name assigned or annotated in its body, in order; `methods`, each public or dunder method name mapped to its `def` lines in order (a property's getter and setter, overloads). It is found by its module and `__firstlineno__`; if `__module__` was reassigned, by its name and first line in any file of the package, and a class two files could be is a finding |
| Anything else | `kind` only: `function`, `method` or `class` for one defined outside the package's source; `Union` for any union (`int \| None`, `Optional[int]`), `GenericAlias` for any other parameterised type (`list[int]`, `List[int]`), as the classes behind them differ between Python versions; otherwise its type's name (`int`, `module`, `TypeVar`) |

```json
{
  "greet": {
    "def": "def greet(config: Config, name: str) -> str",
    "kind": "function"
  }
}
```

Keys are sorted, the indent is two spaces, the text is ASCII and ends with one newline. The check compares
parsed JSON, so a file formatted another way still passes.

## Fixtures a suite may ask for

| Fixture | Type | Holds |
|---|---|---|
| `project_root` | `pathlib.Path` | The project's root: the nearest directory with a `pyproject.toml` |
| `manifest` | `charter.Manifest` | The validated `[tool.charter]` table |
| `project` | `charter.Project` | The installed project: its distribution, import package and own suites |
| `subject` | `types.ModuleType` | The project's package, imported on first use |

All four are session-scoped. With a `charter-vN` claim the project is found before pytest starts; otherwise
only when a suite asks for `project` or `subject`, so a project that only claims a role contract needn't be
an installable package. A package that fails to import fails the tests that asked for `subject`. `subject`
imports nothing until a new Python process has imported every module of the package and reported: if that
process ended first (`os._exit`, a crash) or ran past 60 seconds, the tests that asked for it fail instead.

A suite can't have a `conftest.py` or rely on a third-party pytest plugin: its fixtures go in its test
modules, or in a helper module they import.

### Role fixtures: `tests/charter_fixtures.py`

A role contract's suite asks for fixtures by name; the claimant supplies them in `tests/charter_fixtures.py`,
which the kit loads from its path as a pytest plugin (`tests/` needn't be a package, and nothing else in it is
loaded):

```python
import pytest


@pytest.fixture
def config_source() -> dict[str, int]:
    return {"retries": 3}
```

It may define fixtures a suite asks for by name, only. Each of these is exit 3, because it would act on
every test of every claimed suite: a name starting with `pytest_` (a hook, or `pytest_plugins`); a function
marked `@pytest.hookimpl`; an `autouse` fixture; a fixture named as one of the four above or one pytest
itself provides (`tmp_path`, `monkeypatch`, `capsys` and the rest), even through `@pytest.fixture(name=...)`.
For the run the working directory is taken off `sys.path` and the project root appended, so the module can
import a helper from the root wherever the command is run from, and an installed package wins over a
directory of the same name. A fixture that registers a pytest plugin while tests run fails the run.

## What `charter-v1` checks

The suite checks clauses 1 to 8 of [the charter](https://github.com/andronics/charter/blob/main/docs/design/0001-module-charter.md),
as below. Clause 9 is the runner's: a suite that is missing, empty or skips a test fails it. Nothing checks
clause 10.
What the suite leaves to a reviewer, the known gaps included, is the
[review checklist](https://github.com/andronics/charter/blob/main/docs/charter-v1-review.md).

| Clause | Checked | Not seen |
|---|---|---|
| 1 | The file `record` names exists; each `setup` entry names a function of the module (this imports the package and the module named) | What the record says |
| 2 | The package (imported) has `__all__`, a list or tuple of unique strings, each of which it has (a module `__getattr__` may answer) or, as `from package import *` does, a submodule it then imports; its surface, rendered as [above](#the-surface-snapshot), equals `charter-surface.json` at the root, which must exist. Each difference is a line: a name added or removed, or the member and old and new text that changed. Every parameter and the return of each exported function and each public or dunder method of an exported class is annotated, `self`, `cls` and `__init__`'s return excepted (an overloaded one: its overloads; a class body's `go = impl`: the def of `impl` there or at the top of its module) | What a function or class defined outside the package takes; a value's type parameters (`type X = ...` is a `TypeAliasType`); a nested class; inherited methods; the signature a decorator without `functools.wraps` hides (the wrapper's is rendered). An exported lambda; unannotated attributes; a method assigned any other way (imported, or wrapped in a call). What a submodule listed in `__all__` holds, and public submodules outside it. That a `Protocol` appears only where a caller supplies or swaps |
| 3 | The installed distribution's version is three integers, the first at least 1, with any PEP 440 pre, post, dev or local suffix and no epoch, or is exactly `0.0.0` (unreleased). A static `[project] version` is the same one (`1.0.0-rc.1` is `1.0.0rc1`; `1.0` is not `1.0.0`) | That a change failing a test from the previous major is released as a major |
| 4 | No `os.environ`, `os.environb`, `os.getenv` or `os.getenvb`, imported or used, and no `from os import *`, outside the body of a `setup` function. A listed function's defaults and decorators, and the helpers it calls, are outside it | Indirect reads: `getattr(os, "environ")`, `os.path.expandvars` and `expanduser`, `os` assigned to another name, `import_module("os")`. That values arrive as typed records |
| 5 | Outside the body of a `setup` function: no use of the builtin `print`; no `logging.basicConfig`, `logging.disable`, `dictConfig` or `fileConfig`, used or imported by name (so a re-export can't hide one); no call of a method named `addHandler`, `removeHandler`, `setLevel` or `setFormatter`, or of a list method that changes `.handlers` (`append`, `extend`, `insert`, `remove`, `pop`, `clear`, `reverse`, `sort`); no `.handlers` or `.propagate` set or deleted; no root logger (`logging.debug` to `logging.critical`, `warn`, `fatal`, `log` and `root`, used or imported; `getLogger` with no name, `None` or `""`); no `getLogger` with a literal name that isn't the package or under it (`__name__` and any other expression pass). Anywhere, setup functions and `TYPE_CHECKING` blocks included: no import of `opentelemetry.sdk` or `opentelemetry.exporter`, and no `Requires-Dist` (extras included) on `opentelemetry-sdk`, its extensions or an `opentelemetry-exporter-*`. The receiver's type isn't known, so those methods and attributes are found on any object, except `.handlers` and `.propagate` of `self` itself, which are a class's own unless the class names `logging.Logger` or `logging.RootLogger` as a base | A bound method called by another name, `getattr`, `disabled`, `level`, `captureWarnings`, `sys.stdout`, another library's `print`. `self.handlers` or `self.propagate` of a Logger subclass through a base of its own or a name assigned from `logging.Logger`, or of a `self` that is rebound or outside a class. A logger reached through `.parent`, `.root` or `manager`, `getLogger` bound to another name, or a name held in a variable. Secrets in records |
| 6 | Every module of the package is imported (not `__main__`), and one that can't be fails, but one that imports a module only another platform builds (`msvcrt` on Linux; not an optional one such as `_sqlite3`) is left out. Nothing is imported unless clause 7's new process imported every module first and reported. Every exception class the package defines (`BaseException` subclasses included, warnings not), found in its modules, class bodies and base classes, derives from one base, which the package's `__all__` lists under its own name, bound to that class. Each class's `category`, inherited or its own, is a string among `invalid`, `not_found`, `conflict`, `unavailable` and `failed`. No class statement inside a function derives from any exception class, warnings aside. `__main__` is read, not imported: its exception classes derive from the module's base and have a category. Naming a base found only in the source may import its module, or ask a lazy `__getattr__` | A class built by `type(...)` and kept in a function or container; one whose `__module__` names another package; a class in a function or `__main__` whose base is held in a variable the suite can't follow, or can't be imported. An instance that overrides `category`, other exceptions that escape, secrets in messages |
| 7 | Import half: a new Python process (`-I -B`, empty environment, the suite's `sys.path`, an the package's own files compiled afresh) imports every module of the package but `__main__`, the module's own suites left out, a submodule its `__init__` never imports included. Its stdout must be exactly its own report and its stderr empty, so `print`, a write to either stream, a warning shown and output from an exit hook after the report all fail; it must exit 0 within 60 seconds. For each module it reports an exception on import (`SystemExit` included), a warning attributed to one of the package's own files, or past the module's own frame to the import itself (any category, recorded whatever the filters; a dependency's own warning doesn't count), a thread started (an audit hook on `_thread`, joined or not), a change to the root logger's handlers, level, filters or `disabled` (`basicConfig` included), and a replaced `sys.stdout` or `sys.stderr`. `os._exit` or a crash before the report fails. A module whose import raises `ModuleNotFoundError` naming a module only another platform builds is for another platform, and passes. A process that ends before its report, or hangs, names the module it was importing. Source half: no `__del__` spelled as a name anywhere (a def, `X.__del__ = f`, a keyword) or given to `setattr` as a literal; no import of `atexit`, `__import__`, `importlib.__import__` and `importlib.import_module` given the literal `"atexit"` (as `name=` too) included. Setup functions and `TYPE_CHECKING` blocks are not exempt | Import half: a process started, a file or socket opened, other loggers' configuration, warning filters changed, a thread started without `_thread`. Source half: `weakref.finalize`, signal handlers, `__del__` given as a string any other way |
| 8 | Every import, at any depth, and `import_module` or `__import__` given an absolute literal (and, for `__import__`, no level or a literal 0): the standard library of any Python the kit supports, the module itself or a declared dependency (`Requires-Dist`, extras included; see below). Never `charter`, an installed suite's package, or the module's own suite. No requirement that no extra gates is on `charter`, or on a distribution that publishes a suite and that the module imports nothing of (in a shared top level, by the full imported name; a provider whose files list nothing under it counts as imported). `TYPE_CHECKING` blocks are exempt. Each declared requirement without a marker is installed. No declared dependency's `Requires-Dist`, followed at any depth, reaches the module; an edge whose marker can't hold without an extra is followed only when the requirement before it requests that extra (`middle[plugins]`) | A relative or computed name given by call. A cycle through a distribution that isn't installed. That the record names each dependency |

Every `.py` file of the package is read, `__main__.py` included, except the suites the module publishes
itself. A failure lists each place as `path:line: clause N: <why>`. A `setup` entry that doesn't resolve
(clause 1) exempts nothing.

For clause 8, each top-level name an import uses is mapped to the installed distributions that provide it:
`importlib.metadata.packages_distributions()`, then each declared distribution's recorded files, and its
top-level `.pth` files for an editable install. A directory listed there gives its packages and modules;
at a repository root (a `pyproject.toml`, `setup.py` or `setup.cfg` beside them) only those with
`__init__.py`, less the helpers setuptools leaves out of a flat layout (`tests`, `scripts`, `docs` and the
like). A redirector gives the names it maps, when setuptools, editables, meson-python or
scikit-build-core wrote it; any other finder gives none. The module's own `.pth` gives nothing. So PyYAML
provides `yaml`. The import passes when any provider
is declared, which lets one declared distribution of a namespace package such as `opentelemetry` through.
Names are compared lower-cased, with `-` and `.` as `_`. Every other import is reported, naming the
distributions that provide it. A declared dependency that can't be read (its marker or extra left it
uninstalled, or nothing it installs names an import) answers only to its own name, in any case:
`import my_lib` passes for a declared `my.lib`, `import PyQt6` for `PyQt6`, and any other name is
reported, the message naming the dependencies it couldn't read. Install
every extra in the environment the suite runs in (`uv sync --all-extras`) so that each one is read.

## The manifest

A claimant says what it claims in its `pyproject.toml`:

```toml
[tool.charter]
contracts = ["charter-v1"]
record = "docs/design/0001-scope.md"
setup = ["settings:Settings.resolve"]
```

| Key | Required | Holds |
|---|---|---|
| `contracts` | Yes, at least one | Identifiers of the form `name-vN`, each once |
| `record` | With a `charter-vN` claim | The scope record's path from the project root; it must stay inside the root, symlinks followed |
| `setup` | No | Setup functions, such as `package.module:Class.method`, each once |

No other key is allowed. The definition for every language is
[manifest-v1.schema.json](https://github.com/andronics/charter/blob/main/schema/manifest-v1.schema.json).

A definer offers a suite by naming its package, not an attribute, in the `charter.suites` entry-point group:

```toml
[project.entry-points."charter.suites"]
charter-v1 = "charter.suite"
```

## Stability

The interface is the two commands and their exit codes, the three exported names, the four fixtures,
`tests/charter_fixtures.py`, the `[tool.charter]` manifest, `charter-surface.json` and the `charter.suites`
entry-point group. The kit is versioned by [semantic versioning](https://semver.org/). What a claimant
cares about is whether moving its pin can change its verdict, so from 1.0.0:

| Release | What it may do |
|---|---|
| Patch | Fails no module that passed |
| Minor | Adds a suite beside the old ones, such as a `charter-v2`, or a runner option. The command has no option beyond `--help` and `--version`, and adding one needs a design record first |
| Major | Breaks the runner or the manifest, removes a suite, or tightens a `charter-v1` check |

Closing a gap in a `charter-v1` check can fail a module that passed, so it is a major release even when it
reads as a bug fix: its PR title needs the `!` (see [Release Process](Release-Process)).

Before 1.0.0 none of this is promised: a breaking change bumps the minor version and a feature the patch.

The kit's version isn't the charter's. `python -m charter --version` reports the kit's; `charter-v1` names
the major version of the charter itself (see [Amending the Charter](Amending-the-Charter)). Breaking changes
are announced in the CHANGELOG. Nothing is deprecated.
