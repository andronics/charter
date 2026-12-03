# 0001: The module charter, v1

<!-- Add a line for this record to the index in docs/design/README.md (CI checks). -->

Status: Approved
Date: 2026-12-03
Authors: Stephen Cox

## Context

Tech debt builds up where a decision is cheap to make and expensive to undo. For a shared module those
decisions are its boundaries: what it exports, how it is configured, how it reports errors and what it
depends on. Each is made once and then copied into every consumer. This record fixes them once, for every
shared module, before more modules are built. It is a charter: one founding document that says what a
module is and what membership costs. It implements no module and splits no existing library.

### What it cost last time

Our first shared library (below, "the library") is one package with one version and four modules: settings
(1,763 lines), pipeline (646), metrics (282) and secrets (89). Its scope was the mechanism two projects had
in common: set by who shares the code, not by why it changes. From its history and its five consumers' pins:

- 17 releases in three days after v0.1.0 each changed exactly one module: settings 10, pipeline 5, metrics
  1, the package's `__init__.py` 1. No release changed two.
- Four were breaking (v0.2.0 to v0.5.0), all in settings, each a minor bump under 0.x.
- Consumers drifted: two that use only settings and secrets pin v0.2.0; one that adds metrics pins v0.4.1;
  two that use all four modules pin v0.5.0.

### Already decided (not reopened here)

- **The words.** A *charter* is one founding document that defines what something is and the terms of
  membership. Whoever joins accepts it whole; it isn't negotiated per module. This record is the charter
  for modules. A *contract* is an agreement at one boundary between two parties, and can be checked: an
  API, a `Protocol`, `config-v1`. A *constitution* is the wider rulebook for agents and decisions; the
  charter is the part of it that covers modules, and the rest is out of scope here.
- **The Common Closure Principle (CCP):** things that change for the same reason belong in one package;
  for different reasons, in different packages. *Test:* one fix touches one package. *Here:* the library's
  modules never changed together, yet share a version.
- **The Common Reuse Principle (CRP):** a consumer shouldn't depend on what it doesn't use. *Test:* no
  consumer takes a release for a change it doesn't care about. *Here:* a consumer of only settings and
  secrets saw 6 of the 17 releases change only the pipeline or metrics.
- **The Reuse/Release Equivalence Principle (REP):** what is reused is what is released, so every package
  costs a release. CCP pulls towards bigger packages and CRP towards smaller; each case is settled from how
  often its parts change together in the git history.
- **Two layers.** Layer 1 is borrowed: one existing standard per kind of boundary (OpenAPI, JSON Schema,
  CloudEvents and AsyncAPI, OpenTelemetry, `typing.Protocol`, SemVer with Conventional Commits; our own CLI
  spec for command lines), each adopted when the first real boundary of its kind appears. Contracts are
  written in these. Layer 2 is this charter: only what *every* module needs.
- **Conformance, not inheritance.** A module meets the charter, or a contract, by shape, never by
  importing or subclassing shared code, and proves it by passing the suite. *Test:* a conforming module
  has no run-time dependency on this project. *Here:* our projects' `config.py` exports a fixed set of
  names (`SETTINGS`, `CONFIG_ENV`, `Config`, `ConfigError`, `load_config`) and callers use only those, so
  a project that kept its own engine still fits.
- **Telemetry** goes through the OpenTelemetry API only. Prometheus is an exporter the application picks.

### How the draft was tested

A ten-clause draft was applied on paper to two kinds of real module. **Settings:** the library's settings and
secrets modules, the `config.py` of three of its consumers, and the engines of three projects that don't use
it. **Logging:** the logging setup of five projects. Where a clause didn't fit, the clause changed, not the
example:

| # | Draft clause | Settings | Logging | What changed |
|---|---|---|---|---|
| 1 | Scope record; a manifest with name, version and contracts | Fits | Fits | The manifest is a table in the package's own manifest, with no second name or version |
| 2 | The surface is declared as a `Protocol` | No: 12 names, none a Protocol; `Secret`'s contract is behaviour | No: one function | A `Protocol` only for what a caller supplies or swaps |
| 3 | Changing public behaviour is breaking | Too wide: every fix changes behaviour | Same | Breaking is what fails a test from the previous major; versions start at 1.0.0 |
| 4 | Never reads the environment or files | No: that is its job (`Settings.resolve`) | Partly: one project's reads `JOURNAL_STREAM` | Allowed in a setup function only; values arrive as typed records |
| 5 | Never configures handlers or levels | Fits: it never logs, and returns `Resolved.warnings` | No: that is its job | The same exemption; telemetry is optional |
| 6 | A base exception with subclasses; a shared category, with `invalid` as exit code 2 | `ConfigError` has neither, and `secret.py` imports it from settings; the CLI spec gives a configuration error exit code 3, not 2 | Untested: none of the five raises an error of its own | The category is a string on the class; subclasses are optional; every error a module defines derives from its exported base; the CLI spec takes its codes from the categories |
| 7 | Import has no side effects; explicit start and stop | Fits: no I/O before `resolve()` | Partly: one project's holds an open log file | Setup functions are idempotent; nothing is released in `__del__` |
| 8 | Standard library and lower modules only | No: PyYAML | Fits | Third-party packages are allowed when the scope record names them |
| 9 | A module publishes the suite for what it claims | Definer and claimant were one role | Same | The definer publishes; the claimant runs |
| 10 | Split API from implementation where swapping is likely | One engine: no split | The API half exists already: stdlib `logging` | "Likely" becomes "a second implementation exists" |

### Not checked

- The CLI spec (its own project) is itself Proposed, and is meant for every project, not only this one.
  Its sections 4 and 5 were amended beside this record, so that its error codes are clause 6's categories.
  The rest of it was read, not reviewed.
- Some of the projects examined were read only in part, or only for their imports and pins.
- No TypeScript configuration or logging was read, only a retry helper.
- The kit doesn't exist. The sketch's one test was run once, against a throwaway package; the runner and
  the rest of the suite have never run. The manifest's schema was checked against its meta-schema and
  against the sketch's manifest; no kit reads it yet.
- The name `charter` (open question 6) wasn't looked up on PyPI or npm.

## Decision

This record is the module charter, version 1.0, claimed by a module as `charter-v1`. It has five parts.

### 1. Purpose

A module is a unit with one reason to change that anyone can reuse without taking what they don't need.
The first half is the Common Closure Principle (CCP) and the second is the Common Reuse Principle (CRP).
Every obligation in part 3 serves one of them, or the Reuse/Release Equivalence Principle (REP), which
puts a price on both.

### 2. Membership

Three things make something a module: a manifest, a scope record, and passing the charter's suite. Pass
the suite and it is a member, whoever wrote it and in whatever language. Membership is whole: a module
takes on every obligation, and none is negotiated for one module.

#### The manifest

The charter defines the manifest's three fields, not the file they live in:

| Field | Holds |
|---|---|
| `contracts` | What the module claims to pass, as identifiers of the form `name-vN`: this charter (`charter-v1`) and any role contract (`config-v1`) |
| `record` | The path of its scope record (clause 1), from the root of its repository |
| `setup` | Its setup functions (part 3), in its ecosystem's notation, such as Python's `package.module:Class.method`; it may be empty |

Their definition for every language is the JSON Schema at `schema/manifest-v1.schema.json`. That is
Layer 1's standard for files and config, applied to a boundary of our own. Each ecosystem keeps its copy
of the manifest in the package manifest it already has, and that copy is checked against the schema by
the ecosystem's kit: in Python the `[tool.charter]` table of `pyproject.toml`, in TypeScript the `charter`
key of `package.json`. A module's name and version stay where its language keeps them.

Python is the only language the obligations were tested in. Proposed for TypeScript, and untested:
`exports` in `package.json` as the export list, `interface` for `Protocol`, and a static `category` on the
`Error` subclass. Its logger isn't decided.

#### The suite

A suite is a package of ordinary pytest tests, published inside its definer's distribution and found by an
entry point. A claimant runs every suite it claims with one command. There is no auto-loaded pytest plugin.

- **Publishing.** The definer ships the suite as a subpackage its `__init__` never imports (the charter's
  own, for Python, is `charter.suite`) and names it in the entry-point group `charter.suites`. The suite's
  version is its distribution's; the version of what it tests is in the identifier (`charter-v1`).
- **Running.** `uv run python -m charter` reads the claimant's `[tool.charter]`, checks it against the
  schema, finds each claimed suite by its entry point and runs them in one `pytest --pyargs`. It fails
  when a claimed suite isn't installed, collects nothing or skips a test.
- **Subjects.** `charter-v1` tests the claimant's own package, which the runner finds from
  `pyproject.toml`. A role contract's suite asks for a fixture by name, which the claimant's `conftest.py`
  supplies.

With the settings module as the claimant (a sketch: the names are illustrative):

```toml
# charter's pyproject.toml: the definer names its suite
[project.entry-points."charter.suites"]
charter-v1 = "charter.suite"

# the settings module's pyproject.toml: the claimant names what it claims, never an import path
[tool.charter]
contracts = ["charter-v1"]
record = "docs/design/0001-scope.md"
setup = ["settings:Settings.resolve", "settings:Settings.read_file"]

[dependency-groups]
dev = ["charter @ git+https://github.com/andronics/charter@v1.0.0"]
```

```python
"""charter/suite/test_errors.py: clause 6."""

import importlib
import inspect
import pkgutil
from types import ModuleType

CATEGORIES = {"invalid", "not_found", "conflict", "unavailable", "failed"}


def defined_errors(package: ModuleType) -> set[type[Exception]]:
    """Every exception class the package defines, exported or not."""
    names = [m.name for m in pkgutil.walk_packages(package.__path__, f"{package.__name__}.")]
    modules = [package, *map(importlib.import_module, names)]
    return {
        obj
        for module in modules
        for obj in vars(module).values()
        if inspect.isclass(obj)
        and issubclass(obj, Exception)
        and obj.__module__.split(".")[0] == package.__name__
    }


def test_errors_share_an_exported_base_and_a_category(subject: ModuleType) -> None:
    """`subject` is the claimant's package, imported by the runner."""
    errors = defined_errors(subject)
    roots = {e for e in errors if not any(e is not o and issubclass(e, o) for o in errors)}
    assert len(roots) <= 1, f"more than one base exception: {roots}"
    assert all(root.__name__ in subject.__all__ for root in roots), "the base isn't exported"
    for error in errors:  # read from the class: no instance is ever built
        assert getattr(error, "category", None) in CATEGORIES, error
```

What the charter's suite checks for each obligation, and what it leaves to a reviewer:

| Clause | The suite checks | Left to review |
|---|---|---|
| 1 | The manifest fits the schema, and the record it names exists | That the record gives one reason to change |
| 2 | `__all__` exists and matches a committed snapshot of names and signatures (a recommendation) | Behaviour the module's own tests don't cover; that a `Protocol` appears only where a caller supplies or swaps |
| 3 | The version is SemVer and at least 1.0.0 | That a change failing a test from the previous major is released as a major |
| 4 | No `os.environ` or `os.getenv` outside the listed setup functions | That configuration arrives as typed records and is checked on construction; that a setup function takes its sources as parameters |
| 5 | No `print`, and no handler, level or `basicConfig` call, outside the listed setup functions; no import of an OpenTelemetry SDK or exporter | That no log record holds a secret; that each setup function deserves the name |
| 6 | Every exception class the package defines, exported or not, derives from one exported base, and its `category`, read from the class, is one of the five | That no instance overrides its class's category; that no exception the module doesn't define escapes it; that no message holds a secret, which each module tests for itself with a sentinel value |
| 7 | Importing in a new process with an empty environment gives no output, no thread and an untouched root logger; no `__del__` and no `atexit` in the source | That start and stop are explicit; that a setup function is idempotent, which each module tests for itself |
| 8 | Imports are the standard library plus declared dependencies, found by walking every import in the source; no declared dependency depends back on the module; nothing imports a kit | That the record names each third-party dependency, and that each is worth its cost |
| 9 | The runner itself: it fails on a missing suite, an empty collection or a skip | That the suite runs in CI |
| 10 | Nothing | Whether a second implementation exists |

A role contract works the same way with the roles moved: the settings module would publish `config-v1`,
the shape of the `config.py` exports above, and each project's `config.py` would run it, whether or not
that project is a module.

### 3. Obligations

In these ten clauses a **module** is one package with its own version. A **setup function** is a public
function the application calls to read or change process-wide state on its behalf, such as
`Settings.resolve()` or a logging module's `configure()`; clauses 4, 5 and 7 bind everything outside a
module's setup functions. A **kit** is one language's runner for suites. The names are Python's.

1. **Scope record and manifest.** One design record gives the module's single reason to change, what it
   owns, what it doesn't, its setup functions, and each third-party dependency with its reason. The
   manifest (part 2) names that record, what the module claims and its setup functions.
   *Prevents:* growth by accretion. "What two projects share" let settings, metrics and a pipeline all
   into one library; a reason to change can be held against a diff. A version that has no second copy
   can't drift. *Serves:* CCP.
2. **Small public surface.** The surface is exactly the export list (`__all__`), fully typed; everything
   else is private. A `Protocol` declares only what a caller supplies or may swap. Start minimal: adding is
   free, removing is breaking.
   *Prevents:* accidental API: whatever can be imported gets used, and then can't be removed. A consumer
   depends only on what was offered. A Protocol for everything adds a type that checks nothing: `Secret`'s
   contract is that `str()` is masked, which only a test can state. *Serves:* CRP.
3. **Versioning.** Each module has its own SemVer version, from Conventional Commits, starting at 1.0.0. A
   change is breaking if it removes or renames anything in the surface, or makes a test from the previous
   major fail.
   *Prevents:* a consumer taking a breaking change for a routine one: the library's four were minors. One
   version per module moves only when that module changes, and only that module's users see it move.
   *Serves:* CCP and CRP.
4. **Configuration.** A module takes its configuration as typed arguments: a frozen record of plain values,
   nested where it needs to be. A secret arrives wrapped, as anything with `reveal()` (the secrets module's
   `Secret`), and is revealed where it is used. The module checks its own invariants when constructed and
   raises `invalid`. It reads the environment, a file it wasn't handed, or any other process-wide source
   only in a setup function, which takes each source as a parameter (`resolve(path=None, environ=None)`).
   *Prevents:* hidden inputs, which make a module untestable without patching globals and let two modules
   read one variable two ways. Taking values, not keys, keeps a module usable with any engine, flat keys
   or nested records, so no consumer takes the settings module only because another module was written
   against it. *Serves:* CRP.
5. **Observability.** A module logs through `logging.getLogger(__name__)`. If it records metrics or traces,
   it uses the OpenTelemetry API and nothing else. It never prints, and never sets handlers, levels,
   formats, propagation, registries or exporters, except in a setup function that exists to do so. No log
   record holds a secret value.
   *Prevents:* a library overriding the application's output. One project's logger clears its handlers and
   sets `propagate = False`, so the application's root handlers never see its records. The exporter stays
   the application's choice, so no module's release brings one. *Serves:* CRP.
6. **Errors.** One base exception per module, which is exported. Every exception class the module defines
   derives from it, exported or not. Subclasses exist only where a caller would handle them differently,
   and a different category is such a difference: `category` is a class attribute, one of the strings
   `invalid`, `not_found`, `conflict`, `unavailable` (retry may help) or `failed`. A reader treats any
   other value as `failed`. These five are the source of truth: the CLI spec's error codes follow them
   (part 4). No secret value appears in a message or a chained cause.
   *Prevents:* modules depending on each other for error types. The library's secrets module imports
   `ConfigError` from its settings module inside a function, to hide the cycle. A string needs no import,
   so the bottom of the stack carries a category and still depends on nothing, and a retry module can act
   on `unavailable` from any module without importing it. *Serves:* CRP.
7. **Lifecycle.** Importing a module does no I/O, starts nothing, registers nothing and prints nothing. A
   module that holds a resource has an explicit start and stop, or is a context manager; it releases
   nothing in `__del__` or an exit hook. A setup function is idempotent.
   *Prevents:* import order becoming behaviour, and resources whose lifetime nobody chose. One project's
   configuration manager reads the environment in its constructor and stops its watcher thread in
   `__del__`; `logging.basicConfig` does nothing, silently, on a second call. An import that does work is
   work every consumer takes, whether or not it uses it. *Serves:* CRP.
8. **Dependencies.** A module depends on the standard library, on modules below it, and on the third-party
   packages its scope record names. There are no cycles, deferred imports included. Nothing depends at run
   time on a kit or a suite.
   *Prevents:* every dependency of a module reaching every consumer of it, and a cycle, which makes two
   modules one release whatever their version numbers say. Where a module sits (secrets at the bottom with
   no dependencies; nothing depending on the pipeline) belongs in that module's scope record: it isn't a
   rule every module needs. *Serves:* CRP and CCP.
9. **Suites.** The charter and every contract has a test suite, published by whoever defines it. A module
   runs the suite of everything it claims, in CI, with no test skipped, and passing is conformance. Suites
   and kits are development dependencies only.
   *Prevents:* a claim nobody checks, and conformance argued from prose. A suite changes when what it tests
   changes, so it lives with the definer, not in each claimant. *Serves:* CCP.
10. **API and implementation split, on evidence only.** A module is one package unless a second
    implementation exists, or a design record commits to one. Then the API package holds the Protocols and
    the suite and has no dependencies, and implementations depend on it, never the reverse.
    *Prevents:* paying a second release line for a split nobody uses. When it is used, a caller of the API
    never takes an implementation's release. Logging and telemetry need no API of ours: stdlib `logging`
    and the OpenTelemetry API already are that half. *Serves:* REP.

### 4. Out of scope

The charter leaves each kind of boundary to its Layer 1 standard:

- HTTP interfaces: OpenAPI.
- File and configuration formats: JSON Schema. The charter's own manifest is the first use.
- Events: CloudEvents and AsyncAPI.
- What telemetry is named and where it goes: OpenTelemetry. Clause 5 says only which API a module calls.
- An interface between two parties in one process, a role contract such as `config-v1`: `typing.Protocol`,
  and that contract's own suite.
- How versions are numbered and commits are worded: SemVer and Conventional Commits. Clause 3 says only
  that each module has its own version.
- Command lines, their output and their exit codes: our CLI spec (its own project). Its error codes
  are clause 6's five categories plus `interrupted`, which only a CLI sets. It gives `invalid` exit code 2
  when the value came from the command line and 3 when it came from configuration, which by clause 4 only
  the application knows.

It leaves to the wider constitution who approves a record, what an agent may do without asking, and who
settles a dispute. The charter governs modules, not agents.

### 5. Amendment

- The charter changes only by a design record that supersedes or amends this one.
- This is charter 1.0, claimed as `charter-v1`. Its version moves on any change to an obligation. A removed
  or tightened obligation, a new one included, is a new major (`charter-v2`): a member of the old one may
  not pass it, or a consumer of one loses a guarantee. Any other change is a minor, which no module has to
  claim again.
- Every new clause must apply to every module, name the principle it serves (CCP, CRP or REP), state what
  it prevents, and come with its test or a "Left to review" entry. A rule for some modules is a contract
  or a scope record, not a clause.

This part is what stops the charter growing the way the library did: there each addition was approved on its
merits, and nothing said what an addition had to be.

## Alternatives considered

- **A shared base class or helper package that every module imports.** Every consumer of every module
  would take its releases (CRP). Lost to conformance by shape.
- **A shared `errors` package with a category enum.** The secrets module could no longer be free of
  dependencies, and a sixth category would be a release for every module. Lost to a string attribute.
- **Reading `category` from an instance**, so that one class could carry several. The suite can't build a
  module's errors, because it doesn't know their arguments, so the rule could only be reviewed; and a
  module is a member by passing the suite, not by being read (conformance, not inheritance). The other
  way round, every module would owe the suite a factory for each error it defines. Lost to a class
  attribute, which the clause already implied: a different category is a different way to handle an
  error, and so a subclass.
- **Requiring every error a module raises to be exported**, so that the suite finds them in `__all__`.
  It would grow each surface with names no caller catches, every one then breaking to remove (clause 2,
  CRP), and "raises" can't be read from code. Lost to a rule on what a module *defines*: each of its
  exception classes derives from the one exported base, so the suite finds them by walking the package
  and a caller catches them all through the base. What the suite still can't see, an exception from the
  standard library or a dependency escaping, is left to review.
- **The CLI spec's own codes, `usage` and `config`, as categories.** A module can't tell them apart,
  because clause 4 keeps it from knowing where a value came from. Lost to `invalid`, with the CLI choosing
  the exit code.
- **A `module.toml` beside the package manifest**, with name, version and contracts. Two copies of a
  version drift unless release-please is taught the second. Lost to a table in the manifest that exists.
- **Modules declare the library's `Setting`s** (flat dotted keys). Every module would depend on one engine,
  and an application's nested records couldn't feed them. Lost to typed records.
- **Exempting the settings and logging modules whole** from clauses 4 and 5. An exempt module could read
  or configure anything at import. Lost to exempting named functions.
- **An auto-loaded pytest plugin** (`pytest11`). Tests would appear in every environment the kit is
  installed in, which is the effect at a distance clause 7 forbids of an import. Lost to one command.
- **Suites listed by import path in each claimant.** Moving a suite breaks every claimant, and nothing
  fails when a claimed suite is left off the list. Lost to entry points and a runner.
- **Keeping "secrets at the bottom" and "nothing depends on the pipeline" in clause 8.** True of two
  modules, not of every module. Moved to their scope records.
- **Two names, `charter` for the spec and `conform` for the kit.** Neither would have to be divided
  at the split, and the kit's tags couldn't be read as versions of the charter. Lost to one name for
  both (open question 6).
- **An Obsidian vault template as the overlay**, the only one without a language. It renders a vault with
  its own record format, and this isn't a vault.

## Consequences

- **Easier:** extracting a module is a checklist and a test run. A retry module can act on any module's
  errors. A project can keep its own settings engine and still use a shared module.
- **Harder:** every module is a release line (REP). Two modules can't share a helper except through a third
  module.
- **For the library's split** (a later record): secrets raises its own error, so the deferred import goes;
  settings depends on secrets and PyYAML and says so; a consumer of settings alone stops receiving pipeline
  releases.
- **The telemetry rule's known cost:** metric names are translated on the way to Prometheus, and the
  service name moves into `target_info`.
- **Rollout:** nothing changes until this is approved. Then the kit, in a later task with its own record,
  then the first module. **Rollback:** supersede this record; no code depends on it yet.
- **Wiki:** no page changes here. The skeleton pages still hold their guidance (`TODO.md`); Introduction
  and API-Reference are written with the kit. On approval, the alternatives above go into `TODO.md`'s
  "Decided against".

### This project

- **Rendered** from our base and Python project templates as `kind: library`. Not from the base template
  alone, as first recommended: its own check (`scripts/base-contract.py`, run by
  `scripts/checks.d/00-base.sh`) requires exactly one stack overlay. Rendered alone in a scratch
  directory, it has no `README.md`, `.gitignore`, `docs/` or stack CI, and `sh scripts/checks.sh` fails
  with ten errors. No spec-only overlay exists.
- **So the spec and the Python kit start as one project.** CCP says they are two packages: the spec changes
  when the rules change, a kit when its language's tooling does. REP says a second project today is a
  release line with nothing in it. **Split when** the first TypeScript kit is needed or a spec-only overlay
  exists, whichever is first: the spec moves out and this repository stays the Python kit. CRP is why a kit
  is per language: a TypeScript project shouldn't install Python to prove it conforms.
- **Two version numbers.** The charter's is 1.0, changed only as part 5 says. The package's is the kit's,
  from release-please. A kit fix isn't a change to the charter.
- **Records** are in `docs/design/`, where the Python template puts them.
- **Named `charter`** (open question 6): the project, distribution and Python package, by a re-render
  from the same template versions. This record keeps its file name, so that its index link holds. The
  `$id` in `schema/manifest-v1.schema.json` is built from `andronics.io`, not the repository, so a
  rename, the split or a change of host leaves it alone. It need not resolve.

### Where it breaks

- **Standard-library-only programs** can't import a shared module at run time, so the charter removes none
  of their duplication. A kit as a development dependency is fine: dev tools stay out of the installed
  program. A standard-library-only *module* can't record metrics, because the OpenTelemetry API is a
  third-party package.
- **The telemetry half of clause 5 is untested.** Neither example records metrics. The real code is the
  library's hand-written Prometheus registry, used by several programs, one of which pins every metric
  name with a golden capture that OpenTelemetry's name translation would have to reproduce.
- **The five categories have no place for "permission denied" or "timed out"**, both of which one
  project's error codes have. They fold into `failed` and `unavailable`.
- **`invalid` has two exit codes.** A CLI has to know where a bad value came from to choose between 2 and
  3. One program exits 2 for a `ConfigError` today, where the CLI spec says 3.
- **One category per class costs subclasses.** One project's `ConfigError` takes its code per instance
  today, and would need a subclass for each category it uses.
- **Clauses 1 and 10 can't be tested**, only reviewed against the git history. A setup function is exempt
  because the manifest says so, and nothing stops a module listing too much.
- **Spec and kit in one project** means a kit fix releases a package whose charter didn't change, until
  the split.
- **TypeScript is untested**, and its first module forces both the bindings and the split.

## Open questions

1. **Where do shared modules live: one repository with separately versioned packages, or one repository
   per module?** *Decided 2026-12-03: one repository per module.* It is the only layout today's templates
   support unchanged: the Python template renders one package per repository, and
   `scripts/checks.d/20-python.sh` compares the root `pyproject.toml` with
   `.release-please-manifest.json`'s `"."` entry. Consumers pin one git tag per repository, which the
   template's tag check follows. The library's modules never changed together in 17 releases, so the one
   thing a shared repository buys, an atomic change across packages, has had no use, and a boundary that
   costs two pull requests to cross is the friction CCP wants. The cost is REP's, per repository: CI, the
   wiki standard and up to two template-update PRs a week. Not tested: release-please's multi-package
   mode, or the tag check with per-package tags. Revisit if two modules keep changing together (then they
   are one module), or past about six modules.
2. **Is nested-record configuration in scope for the settings module?** *Decided 2026-12-03: no.* Process
   settings (`_FILE`, then the variable, then the file, then the default) change with how a program is
   deployed. An application's nested models of its own objects, with references between them, change with
   its domain (CCP). Layer 1 already names JSON Schema for files and config, which Pydantic emits. Clause
   4 holds either way. One thing to settle with it: the library has begun to cross that line, with
   configuration sections that one consumer uses.
3. **What is the order of the first modules after settings and logging?** *Decided 2026-12-03: atomic file
   write, then retry.* Atomic write has no configuration, no setup function and no dependency, so it
   proves the kit end to end with the least to argue about. At least five projects call `os.replace(` or
   `os.rename(`; the copies weren't compared. Retry comes second: it is the first module to read other
   modules' categories, and the first in TypeScript. Two TypeScript projects each have a retry helper of
   about 200 lines that differ in 8, every one of them the error class thrown, which clause 6 removes. It
   also triggers this project's split, so it should follow a proven Python path. Secrets isn't listed
   because it comes with settings, which depends on it.
4. **Is one project for the spec and the Python kit acceptable until the split?** *Decided 2026-12-03: yes*,
   with a request to the base template for a spec-only overlay. The base contract leaves no other way to
   pass the checks today.
5. **Should every module start at 1.0.0 (clause 3)?** *Decided 2026-12-03: yes.* It wasn't in the draft. Under
   0.x a breaking change and a feature both bump the minor, so a consumer can't tell them apart by the
   number, and the library shows the result. 0.x stays for work no other project pins.
6. **What are the charter and the kit called?** *Decided 2026-12-03: `charter` for both*, in place of the
   placeholder `module-contract`.

   | Thing | Name |
   |---|---|
   | The charter's identifier | `charter-v1` |
   | The manifest | `[tool.charter]`, and `charter` in `package.json` |
   | Project, repository and distribution | `charter` |
   | Python package and runner | `charter`, run as `uv run python -m charter` |
   | Entry-point group | `charter.suites` |

   Costs accepted: the split has to settle which of the spec and the kit keeps the name, and a package
   release such as `charter` 1.2.0 can be mistaken for a version of `charter-v1`. `charter-cli` on PyPI
   installs a `charter` command. Pins are by git URL, each module needs the same Dependabot ignore, and
   PEP 518 reserves `[tool.<name>]` for whoever owns the name on PyPI. One wrinkle: by this record's own
   words the charter isn't a contract, yet `charter-v1` sits in the `contracts` field, so that one list
   drives the runner.

## Change log

| Date | Change |
|---|---|
| 2026-12-03 | Approved, with open questions 1 to 5 decided as recommended. |
| 2026-12-03 | Part 2, manifest: a project that isn't a module may claim a role contract such as `config-v1` alone. The schema is to require `record` and a `charter-vN` claim only of a manifest that makes a `charter-vN` claim; as committed it requires both of every manifest. The schema changes with the kit. |
| 2026-12-03 | Clause 3: the suite passes a version of exactly `0.0.0` as unreleased, so that a new module's CI can pass before its first release. |
| 2026-12-03 | Clauses 4 to 8: they don't bind a definer's suite subpackage, which imports pytest and would otherwise fail every definer on clause 8. |
| 2026-12-03 | Clause 2: the snapshot of exported names and signatures is required, not a recommendation, in `charter-surface.json`. Requiring it later would have been a new major. |
| 2026-12-03 | Clause 3: in Python, a SemVer version is three integers, and PEP 440 suffixes are allowed. |
| 2026-12-03 | Clauses 6 and 7: the suite reads `__main__.py` but never imports it, and detects a thread started on import with an audit hook. Warnings are exempt from clause 6. |
| 2026-12-03 | Clause 8: imports under `TYPE_CHECKING` are exempt. |
| 2026-12-03 | Membership: no waivers. No module is excused a check. |
| 2026-12-03 | Correction to "What it cost last time": six projects pin the library, not five, not counting the Python template, which pins it too. Three, not two, use only settings and secrets and pin v0.2.0. Checked: the library pin in each repository's `pyproject.toml` and the imports of the third project. |
| 2026-12-03 | Correction to open question 2: two consumers use configuration sections, not one. Checked: each consumer's settings declarations (`is_section=True`). |
| 2026-12-03 | Correction to "Where it breaks": every one of the six projects exits 2 for a `ConfigError`, not one program. Checked: each command line's `except ConfigError` handler. |
| 2026-12-03 | Correction to "Not checked": the name was looked up on PyPI in part, as open question 6 cites `charter-cli` there. Checked against PyPI: `charter-cli` exists and no project is named `charter`. npm wasn't looked up. |
| 2026-12-03 | The CLI spec moved out to its own project, as amended beside this record. Only the references to its path changed: clause 6's categories are still its source. |
| 2026-12-03 | The rows above were made before this record was first merged: where one differs from the text of the Decision, the row holds, and together they are charter 1.0. |
| 2026-12-03 | Clause 3: a module's first release is 1.0.0, asked for with a `Release-As: 1.0.0` footer (not yet tried). A 0.1.0 release would fail the suite. |
| 2026-12-03 | Part 2, manifest: `record` stays inside the repository root. The schema rejects only a leading slash, so the kit resolves the path and checks. |
| 2026-12-03 | The clause 6 sketch is illustrative and the kit does not copy it: it imports `__main__`, finds nothing for a dotted package, misses `BaseException` subclasses, counts warnings and would walk a suite subpackage. |
| 2026-12-03 | Part 2, the suite: the runner passes suite directories to pytest, not `--pyargs` names, and reads none of the claimant's pytest configuration or conftest files ([0002](0002-python-kit.md)). |
| 2026-12-03 | Part 2, subjects: a role contract's fixtures come from the claimant's `tests/charter_fixtures.py`, not its `conftest.py`. |
| 2026-12-03 | Clause 9: the runner fails unless every collected test of every claimed suite passed, not only on a skip, and when two distributions offer one suite. |
| 2026-12-03 | Clause 1: the suite also fails a `setup` entry that doesn't name a function of the module, which clauses 4, 5 and 7 need in order to exempt it. |
| 2026-12-03 | Clause 5: a declared OpenTelemetry SDK or exporter, extras included, is a finding, not only an imported one. |
| 2026-12-03 | Clause 8: a declared requirement with no marker must be installed where the suite runs. |
| 2026-12-03 | Clause 8: the cycle check ignores a dependency edge gated by an extra, unless the requirement before it asks for that extra. |
| 2026-12-03 | Clause 3: a version with a PEP 440 epoch (`1!1.0.0`) fails: SemVer has none. |
| 2026-12-03 | Clause 3: a static `[project] version` must equal the installed distribution's, spellings normalised as PEP 440 does but the release not padded (`1.0` isn't `1.0.0`). |
| 2026-12-03 | Clause 6: the base is exported under its own class name, and that name is bound to the class. An alias doesn't export it. |
| 2026-12-03 | Clause 6: a module the suite can't import fails it, as its errors can't be checked. |
| 2026-12-03 | Clause 6: exception classes defined in `__main__.py` are checked from source, as the others are. |
| 2026-12-03 | Clause 6: a class defined inside a function must not derive from any exception that isn't a warning. |
| 2026-12-03 | Clause 2: `charter-surface.json` maps each name in `__all__` to an entry rendered from the source with `ast.unparse`, so that it is the same on every Python the kit supports: a function's `def` line, decorators included; a function's `@overload` defs beside it; a class's `class` line, its public and dunder attributes and methods; a bound method, its function's; anything else, and a function or class defined outside the package's source, its kind only. The suite fails unless `__all__` is a list or tuple of unique strings that each resolve (a submodule by importing it, as a star import does), and the surface equals the snapshot. |
| 2026-12-03 | Clause 7: the import half imports every module but `__main__` in a new process with an empty environment. Besides output, a thread and the root logger, it fails an exception on import (`SystemExit` included), a warning, a replaced `sys.stdout` or `sys.stderr`, output from an exit hook, an exit code other than 0, and a process that ends before its report or runs past 60 seconds. |
| 2026-12-03 | Clause 2: "fully typed" is checked. Every parameter and the return of each exported function, and of each public or dunder method of an exported class, is annotated, `self`, `cls` and `__init__`'s return excepted; for an overloaded one, the overloads. |
| 2026-12-03 | Clause 2: public submodules and their names outside `__all__` are left to review, as are the annotations of what a submodule listed in it holds. |
| 2026-12-03 | Clause 5: outside setup functions, using the root logger (`logging`'s level functions and `log`, `logging.root`, `getLogger()`) or `getLogger` with a literal name outside the package is a finding. |
| 2026-12-03 | Clause 8: a requirement no extra gates fails on `charter`, and on a distribution that publishes a suite if the module imports nothing of it. A module that also defines a role, or an API package (clause 10), may be depended on for its code. |
| 2026-12-03 | Clauses 6 and 7: a module whose import raises `ModuleNotFoundError` naming a standard library module this platform lacks (`msvcrt` on Linux) is for another platform, and neither clause fails it; the source checks still read it. As committed, a Windows-only submodule behind a `sys.platform` test failed both on Linux. |
| 2026-12-03 | Clause 7: a warning on import counts only when attributed to one of the package's own files, so a dependency's own warning doesn't fail the module, and every module is compiled afresh (an empty bytecode cache), so a `SyntaxWarning` no longer depends on whether a `.pyc` exists. |
| 2026-12-03 | Clause 8: the standard library is that of every Python the kit supports, so an import gated by `sys.version_info` (`annotationlib` on 3.14) passes on 3.13. |
| 2026-12-03 | Clause 7, after review: a warning given with a `stacklevel` past the module's own frame, which lands in the import machinery, counts against the module being imported. Only the package's own files are compiled afresh: an empty bytecode cache for every module could take a large package past 60 seconds. A process that ends or hangs before its report names the module it was importing, and one left running only by a thread that isn't a daemon ends after its report, the thread reported. Clauses 6 and 7 exempt only modules some platform never builds (`msvcrt`, `winreg`, `posix`, `fcntl`, ...), not an optional one a build may leave out (`_sqlite3`, `_tkinter`, `readline`). |
