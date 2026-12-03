# Architecture Internals

How charter works inside: for contributors, reviewers and AI assistants. User-facing behaviour belongs on the other pages.

## Overview

<!-- guidance: one paragraph and, ideally, a diagram (mermaid works on GitHub wikis): the main components and what talks to what. -->

## Components

| Module | Responsibility |
|---|---|
| `charter/__init__.py` | The public names and the version; imports neither pytest nor the suite |
| `charter/_errors.py` | `CharterError` and its subclasses, each with a category |
| `charter/_schema.py` | A stdlib interpreter of the JSON Schema keywords the manifest schema uses |
| `charter/manifest-v1.schema.json` | The shipped copy of `schema/manifest-v1.schema.json`; a test keeps the two byte-identical |
| `charter/_manifest.py` | Finds the root, reads and validates `[tool.charter]`, contains `record` |
| `charter/_discovery.py` | Suites by entry point, the claimant's package and its own suites |
| `charter/suite/` | `charter-v1`'s suite: no tests in it yet |
| `charter/suite/_source.py` | The source model charter-v1's checks share: findings, the package's files, import aliases, `TYPE_CHECKING` blocks, setup functions |

The suite reads the claimant's source and never imports it, except the modules its manifest's `setup` entries name. Files are listed with `rglob`, not `pkgutil`, so a directory without `__init__.py` and `__main__.py` are checked too, and the claimant's own suite subpackages are left out. Names resolve per scope through the file's imports (`import os as o` makes `o.environ` read as `os.environ`). A setup function is exempt only in its body: its decorators and default arguments run at import, so they're checked like any other code.

## Data flow

The runner that joins these steps isn't built yet. The pieces it will call:

1. **Root** (`find_root`): the nearest directory, from the working directory up, with a `pyproject.toml`.
2. **Manifest** (`read_manifest`): `[tool.charter]` is read with `tomllib`, checked against the shipped
   schema, and `record` is resolved to a path inside the root. Whether the file exists isn't checked here.
3. **Suites** (`find_suites`): each claimed identifier is looked up in the `charter.suites` entry-point group
   and its directory found with `importlib.util.find_spec`, which imports the suite's parents, not the suite.
4. **Subject** (`find_project`): `[project] name`, lower-cased with runs of `-`, `_` and `.` made `_`, names
   the import package, which is found without importing it. It must have an `__init__` and not carry a
   standard library name.

Every failure is a `CharterError`; nothing is retried or cached.

The schema interpreter reads the schema itself, so the manifest has one definition. It raises on any keyword,
type or dialect it doesn't implement, even one no manifest would reach. A `pattern` means what it means in
ECMA-262: `$` is the end of the string, and constructs Python reads differently (`\d`, `\w`, `\s`, `\b`, any
other escaped letter or digit, lookarounds, `.`) are refused.

## Design decisions

Why things are the way they are is recorded in [docs/design/](https://github.com/andronics/charter/tree/main/docs/design). Rejected ideas and the reasons are in [TODO.md](https://github.com/andronics/charter/blob/main/TODO.md) under "Decided against".

<!-- guidance: list the decisions that shape the code most, one line each, linking to their design records. -->
