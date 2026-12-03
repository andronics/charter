# Architecture Internals

How charter works inside: for contributors, reviewers and AI assistants. User-facing behaviour belongs on the other pages.

## Overview

The kit is one process around one pytest run. `_cli` reads the manifest (`_manifest`, `_schema`), finds the
suites and the claimant's package (`_discovery`), and calls pytest with its own configuration, the fixtures
suites may ask for (`_plugin`) and a tally that decides the verdict (`_tally`). `charter/suite/` is an
ordinary suite, found by the same entry point as anyone's.

```mermaid
flowchart LR
    CLI["_cli.main"] --> MAN["_manifest + _schema"]
    CLI --> DIS["_discovery"]
    CLI --> PT["pytest.main, isolated"]
    DIS -- "charter.suites entry points" --> SUITE["claimed suites"]
    PT --> SUITE
    PT --> PLUG["_plugin fixtures"]
    PT --> FIX["claimant's charter_fixtures.py"]
    PT --> TALLY["_tally verdict"]
    SUITE --> SRC["claimant's package and source"]
```

## Components

| Module | Responsibility |
|---|---|
| `charter/__init__.py` | The public names and the version; imports neither pytest nor the suite |
| `charter/_errors.py` | `CharterError` and its subclasses, each with a category; `describe`, which names an error by its type alone when its message raises |
| `charter/_schema.py` | A stdlib interpreter of the JSON Schema keywords the manifest schema uses |
| `charter/manifest-v1.schema.json` | The shipped copy of `schema/manifest-v1.schema.json`; a test keeps the two byte-identical |
| `charter/_manifest.py` | Finds the root, reads and validates `[tool.charter]`, contains `record` |
| `charter/_discovery.py` | Suites by entry point, the claimant's package and its own suites |
| `charter/_plugin.py` | The four fixtures every suite may ask for, at module level; the runner's results reach them through `config.stash` |
| `charter/_probe.py` | The import gate: `probe` runs `_import_probe.py` once per run (cached by root, package and `sys.path`) on every module of the package, and `Probe.refusal` says why nothing may be imported in-process; `probe_entries` does the same for a suite's parent packages and the fixtures module before the runner imports them |
| `charter/suite/_import_probe.py` | A script the kit runs by its path, never imported (it sits in the suite, which the charter binds nowhere, as it reads the root logger): reads its payload from stdin, puts the parent's `sys.path` in place, adds an audit hook for thread starts, compiles the package's own files afresh (for the warnings only compiling gives), announces each module on a line before importing it, imports it and writes one report line, each line with a token the parent chose; it ends at once after its report if a thread that isn't a daemon is left running |
| `charter/_tally.py` | A pytest plugin that counts every report and gives the verdict |
| `charter/_cli.py` | `main()`: the flags, the run, the isolated pytest call and the exit code |
| `charter/__main__.py` | `leave(main)`: exit with `main`'s code, or 1 if anything escaped it; with `os._exit`, after flushing, only while a thread that isn't a daemon is running |
| `charter/pytest.ini` | The only pytest configuration a run reads: `xfail_strict`, and a summary of every non-pass |
| `charter/suite/` | `charter-v1`'s suite: one test module per clause, each asserting that a pure function's list of findings is empty |
| `charter/suite/test_clause_01_record.py` | Clause 1: the scope record exists, each `setup` entry resolves |
| `charter/suite/test_clause_02_surface.py` | Clause 2: `__all__` resolves, the exports are fully annotated, and the surface equals `charter-surface.json` |
| `charter/suite/surface.py` | Clause 2's rendering (`exports`, `entry`, `dumps`, `differences`) and `python -m charter.suite.surface`, which writes the snapshot |
| `charter/suite/test_clause_03_versioning.py` | Clause 3: the installed version, read with its own PEP 440 pattern, and a static one in `pyproject.toml` |
| `charter/suite/test_clause_04_configuration.py` | Clause 4: environment reads outside setup functions |
| `charter/suite/test_clause_05_observability.py` | Clause 5: output configuration and other loggers outside setup functions; OpenTelemetry SDK and exporter imports and requirements |
| `charter/suite/test_clause_06_errors.py` | Clause 6: imports every module the source model lists, reads its exception classes through `type` so that none of the claimant's code runs, and scans functions for class statements |
| `charter/suite/test_clause_07_lifecycle.py` | Clause 7: the import half (`check_import`, which reads the run's probe), and the source half, `__del__` and `atexit` |
| `charter/suite/test_clause_08_dependencies.py` | Clause 8: the import walk, `dependencies` mapping each import name to the installed distributions that provide it (`top_levels` reads a distribution's files and editable `.pth`), run-time requirements on a kit or suite, uninstalled requirements and cycles; `check_dependencies` is what both the shipped test and the unit harness run |
| `charter/suite/_metadata.py` | A distribution's `Requires-Dist`, read without `packaging`: name, requested extras, and a three-valued reading of the marker's `extra` (gated, or active for given extras) |
| `charter/suite/_source.py` | The source model charter-v1's checks share: findings, the package's files, import aliases, `TYPE_CHECKING` blocks, setup functions |

The suite reads the claimant's source, and imports it in four places only: the modules its manifest's `setup` entries name (clause 1), the package itself for its `__all__` (clause 2), every module for its exception classes (clause 6), and every module again in a separate process (clause 7). That process runs first: nothing is imported in the runner's own process (by the `subject` fixture, clause 6 or the surface command) unless it imported every module and reported, so an `os._exit` or an import that never ends can't end or hang the run. A module whose import raises `ModuleNotFoundError` naming a standard library module this platform lacks is for another platform: clauses 6 and 7 leave it out. Each turns anything the claimant's code raises but `KeyboardInterrupt` into a finding; clause 2 also reads `__all__` and its items by exact type, so a subclass's methods never run. The snapshot is rendered from the source with `ast.unparse`, not `inspect.signature`, whose output changes between Python versions: a function is found by its code object's file and first line, a class by its module and `__firstlineno__`. Files are listed by walking the package with `os.scandir`, following directory symlinks and visiting each real directory once, not with `pkgutil`, so a directory without `__init__.py` and `__main__.py` are checked too, and the claimant's own suite subpackages are left out. Names resolve per scope through the file's imports (`import os as o` makes `o.environ` read as `os.environ`). A setup function is exempt only in its body: its decorators and default arguments run at import, so they're checked like any other code.

## Data flow

`python -m charter` runs `main()`, which takes these steps in order:

1. **Root** (`find_root`): the nearest directory, from the working directory up, with a `pyproject.toml`.
2. **Manifest** (`read_manifest`): `[tool.charter]` is read with `tomllib`, checked against the shipped
   schema, and `record` is resolved to a path inside the root. Whether the file exists isn't checked here.
3. **Suites** (`find_suites`): each claimed identifier is looked up in the `charter.suites` entry-point group
   and its directory found with `importlib.util.find_spec`, which imports the suite's parents, not the suite.
4. **Subject** (`find_project`): `[project] name`, lower-cased with runs of `-`, `_` and `.` made `_`, names
   the import package, which is found without importing it. It must have an `__init__` and not carry a
   standard library name. Found here only with a `charter-vN` claim; otherwise by the `project` fixture, if a
   suite asks.
5. **Fixtures:** `tests/charter_fixtures.py`, if present, is imported from its path under a private module
   name. Before any claimant or definer code is imported (step 3 on), the working directory, which
   `python -m` puts first, is taken off `sys.path` (that first entry only: a later equal one, as an editable
   install of a `src/` layout adds, stays) and the root appended; both are restored after. It is
   refused if it defines a hook (`pytest_*` or
   `@pytest.hookimpl`), an autouse fixture or one of the four reserved names; a fixture pytest's own plugins
   provide is refused at session start, the first point those plugins are all known.
6. **pytest**, in-process, once: the suites' directories as arguments, relative to the working directory
   (pytest reads `[` and `::` in one as a test selection; one that still has them is refused),
   `-c charter/pytest.ini`, `--rootdir`
   the claimant (relative to the working directory, as pytest expands `$NAME` in it), `--noconftest`,
   `--confcutdir` the claimant (so pytest doesn't list every directory from `/` down to a suite),
   `--disable-plugin-autoload` and `-p no:cacheprovider`, with `PYTEST_ADDOPTS` and `PYTEST_PLUGINS` removed
   from the environment for the call and restored after it. `main` alone reads `os.environ` and the working
   directory, and passes them down: it is charter's one setup function. `pytest.ini` empties `norecursedirs`, so no
   subdirectory of a suite is skipped. The plugins are `charter._plugin`, the tally and a new module holding only
   the fixtures module's vetted fixtures.
   Python running with `-O` is refused before any of this: it strips every `assert`.
7. **Verdict:** the tally records each collected test, by its file's place and node id (two suites outside
   the root can share a node id), against the suite whose directory holds it, the file's own symlink not
   followed; every non-passing collection or test report; every test module or `Test*` class that yields no
   test, and every pytest collection warning; every deselection; every `pytest.exit()`; every plugin
   registered while tests run; and every passing call. The run passes only with pytest's exit code 0, no such report, no empty suite and a passing
   call for every collected test. Each reason names its suite. A reason another already explains isn't printed:
   "no passing call" for a test with its own report, and pytest's exit code 1 when a test failed.

Every failure is a `CharterError`, whose category gives the exit code; nothing is retried or cached. The
command sets 130 itself, and only when pytest reported an exception of exactly `KeyboardInterrupt` or one
reached `main()`: pytest exits 2 for Ctrl-C and for collection errors alike, and calls the same hook for
`pytest.exit()`. Wherever the kit imports code of a claimant's or a definer's (a suite's parent, the fixtures
module, the subject), any `BaseException` but `KeyboardInterrupt` becomes a failure, so a `sys.exit(0)` or a
`pytest.skip` on import can't end or skip the run; `describe` names it, by its type alone when its message
raises. Anything else escaping `main()` is exit 1. `__main__` exits as usual, exit hooks and coverage's data
included, but with `os._exit` after flushing while a thread that isn't a daemon is running, so a thread the
claimant's import left running can't hold the process after the verdict.

The schema interpreter reads the schema itself, so the manifest has one definition. It raises on any keyword,
type or dialect it doesn't implement, even one no manifest would reach. A `pattern` means what it means in
ECMA-262: `$` is the end of the string, and constructs Python reads differently (`\d`, `\w`, `\s`, `\b`, any
other escaped letter or digit, lookarounds, `.`) are refused.

## charter's own claim

charter claims `charter-v1` itself (`[tool.charter]`, with design record 0003 as its scope record). Its one
setup function is `charter._cli:main`, and `charter-surface.json` holds its three exported names. The surface
writer's `main` isn't listed: it is in `charter.suite`, which clauses 4 to 8 don't bind. A unit test runs the
check functions on the project, all but clause 3's, because a 0.1.0 release would fail it; `python -m charter`
runs every clause, so on charter it fails from 0.1.0 until 1.0.0.

## Design decisions

Why things are the way they are is recorded in [docs/design/](https://github.com/andronics/charter/tree/main/docs/design). Rejected ideas and the reasons are in [TODO.md](https://github.com/andronics/charter/blob/main/TODO.md) under "Decided against".

- A module conforms by shape and a suite, never by importing shared code
  ([0001](https://github.com/andronics/charter/blob/main/docs/design/0001-module-charter.md)).
- The claimant's pytest configuration, conftest files and plugins never reach a run
  ([0002](https://github.com/andronics/charter/blob/main/docs/design/0002-python-kit.md), decision 10).
- pytest's exit code isn't trusted: a tally of every report gives the verdict (0002, decision 13).
- The command takes no selection flag, so no invocation runs less than is claimed (0002, decision 14).
- The manifest has one definition, its JSON Schema, read by a small stdlib interpreter, so pytest is the only
  run-time dependency (0002, decisions 8 and 9).
- `__main__.py` is read and never imported (0002, decision 18).
