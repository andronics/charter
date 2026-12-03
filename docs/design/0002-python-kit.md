# 0002: The Python kit

<!-- Add a line for this record to the index in docs/design/README.md (CI checks). -->

Status: Approved
Date: 2026-12-03
Authors: Stephen Cox

## Context

[0001](0001-module-charter.md) is the module charter. It names a kit, one language's runner for suites, and
sketches the Python one: `uv run python -m charter` reads the claimant's `[tool.charter]`, checks it against
the schema, finds each claimed suite by its entry point and runs them in one `pytest --pyargs`, failing on a
missing suite, an empty collection or a skip. This record decides how that kit is built, before any of it is.

The kit is the only thing that turns a claim into a verdict, so it has two jobs that pull against each other:
run arbitrary suites against arbitrary claimants, and never let the claimant's environment change the
verdict. It is a development dependency of every claimant, so whatever it depends on lands in every module's
lock file. And it must be testable in-process, under the template's 80% coverage floor.

### What the planning experiments showed

Run once each, with pytest 9.2.0 on Python 3.13, against throwaway claimants and kits in a scratch directory.
The ones this record leans on hardest (V3, V5, V6) were run again while writing it, and two new findings (N1,
N2) came from that.

| # | Finding | Decides |
|---|---|---|
| V1 | `pytest --pyargs <suite>` in a claimant rendered from the Python template, whose `addopts` has `--cov` and whose coverage floor is 80, exits 1 with every test passing: the claimant's coverage of the suite run is near zero | 10 |
| V2 | `--pyargs` by name loads the claimant's own `conftest.py` files | 10 |
| V3 | Suite directories as arguments, with `-c <kit ini> --rootdir <root> --confcutdir <common suite dir> -p no:cacheprovider`, keep the claimant's ini options and conftests out | 10 |
| N1 | V3 leaks when the suites' common directory is above the claimant's root: a claimant that ships its own suite, or an editable sibling definer, puts the claimant's root `conftest.py` back in. `--noconftest` closes it | 10 |
| N2 | `PYTEST_ADDOPTS` and `PYTEST_PLUGINS` still apply under `-c`; with `PYTEST_PLUGINS=pytest_cov.plugin` the run reads the claimant's coverage settings and exits 1, even with `--disable-plugin-autoload` | 10 |
| V4 | A fixture in the claimant's `conftest.py` reaches a suite in site-packages only by accident of where the rootdir falls | 11 |
| V5 | Fixtures in a plugin passed to `pytest.main(plugins=[...])` are visible to the suite. A session fixture written as an instance method warns: fixtures are module-level, and their state goes in `config.stash` | Fixtures |
| V6 | pytest exits 0 when one of two suites collects nothing, when `PYTEST_ADDOPTS=-k ...` deselects tests, under `--co`, and on a non-strict xpass | 13 |
| V7 | A hand-written `.dist-info` directory on `sys.path` is found by `importlib.metadata.entry_points` | Testing |
| V8 | `importlib.metadata` can't map an editable distribution to its import package | 12 |
| V9 | Hatch's `force-include` breaks under `uv sync`'s editable install; a file inside `src/<package>/` works both editable and from the wheel | 9 |
| V10 | The schema rejects `contracts = ["config-v1"]` and accepts `record = "../../etc/passwd"`; `jsonschema` accepts `"charter-v1\n"` because its `$` matches before a trailing newline; `jsonschema` brings four packages, one of them compiled | 2, 8 |
| V11 | An in-process `pytest.main` inside an outer `pytest --cov` works, so the kit's own tests count towards its coverage | Testing |
| V13 | `pkgutil.walk_packages` followed by `import_module` runs a package's `__main__` | 18 |

## Decision

The decisions below were accepted as recommended after 0001 was approved. Each states what was
decided; the options that lost are under [Alternatives considered](#alternatives-considered).

### Module layout

```text
src/charter/
  __init__.py                 exports CharterError, Manifest, Project; imports neither pytest nor the suite
  __main__.py                 one line: raise SystemExit(main())
  _errors.py                  CharterError and its subclasses, each with a category (clause 6)
  _schema.py                  the stdlib schema interpreter (decision 8)
  manifest-v1.schema.json     the shipped copy of schema/manifest-v1.schema.json (decision 9)
  _manifest.py                find the root, read [tool.charter], validate it, contain `record`
  _discovery.py               suites by entry point, the subject, the claimant's own suite packages
  _plugin.py                  the fixtures every suite may ask for (module-level)
  _tally.py                   the verdict (decision 13)
  _cli.py                     main(): arguments, the pytest call, exit codes
  pytest.ini                  the only pytest configuration a run reads (decision 10)
  suite/                      charter-v1's suite; never imported by __init__
```

The public surface (`__all__`) is `CharterError`, `Manifest` and `Project`: the two dataclasses are there so
a definer's suite can annotate its fixtures. The command line is the other public interface. Everything else
is private. `pyproject.toml` gains:

```toml
[project]
dependencies = ["pytest>=8.4"]

[project.entry-points."charter.suites"]
charter-v1 = "charter.suite"

[dependency-groups]
dev = ["jsonschema>=4.23"]
```

### The run

1. **Root.** The nearest directory, from the working directory up, that holds a `pyproject.toml`. None is
   `not_found`.
2. **Manifest.** `[tool.charter]` is read with `tomllib` and checked against the shipped schema. Absent or
   invalid is `invalid`. `record`, when present, must resolve (symlinks followed) to a path inside the root,
   or it is `invalid`; whether the file exists is clause 1's test, not the runner's.
3. **Suites.** Each claimed identifier is looked up in the entry-point group `charter.suites`. None is
   `not_found`; two distributions offering one identifier is `conflict`. The value must name a package, not
   an attribute, or it is `invalid`. Its directory comes from `importlib.util.find_spec`, which imports the
   suite's parent package but not the suite.
4. **Subject.** Decision 12. Resolved here when a `charter-vN` is claimed; otherwise only if a suite asks for
   `project` or `subject`, so that a role-only claimant needn't be an installable package.
5. **Fixtures.** `tests/charter_fixtures.py`, if it exists, is loaded from its path (decision 11).
6. **pytest**, in-process, with the claimed suites' directories as arguments (decision 10), the kit's
   fixtures plugin, the tally and the claimant's fixtures module as plugins.
7. **Verdict** (decision 13), then the exit code.

### Fixtures

Every suite may ask for four session-scoped fixtures, defined at module level in `charter._plugin` (V5). Their
root and manifest are resolved before pytest starts and put in `config.stash`; `project` is resolved by
decision 12:

| Fixture | Type | Holds |
|---|---|---|
| `project_root` | `pathlib.Path` | The claimant's root (step 1) |
| `manifest` | `charter.Manifest` | The validated `[tool.charter]` table |
| `project` | `charter.Project` | `distribution` (its `importlib.metadata.Distribution`), `package` (its import name) and `suite_packages` (the dotted names of the suites it publishes itself) |
| `subject` | `types.ModuleType` | The claimant's package, imported on first use |

`subject` imports lazily, so a package that fails to import fails a test, with pytest's traceback, instead of
stopping the runner. The exception is a definer claiming its own suite: finding the suite imports its
parent, the subject itself, so an import error there ends the run as `failed`. `suite_packages` comes from the entry points whose distribution is the claimant's own:
it is how charter-v1's checks leave a definer's suite out (decision 15). These four names are reserved: a
claimant's fixtures module that defines one is `invalid`.

```python
"""charter/_plugin.py: the fixtures every suite may ask for (a sketch)."""

import importlib
from dataclasses import dataclass
from importlib.metadata import Distribution
from pathlib import Path
from types import ModuleType

import pytest


@dataclass(frozen=True)
class Manifest:
    contracts: tuple[str, ...]
    record: str | None
    setup: tuple[str, ...] = ()


@dataclass(frozen=True)
class Project:
    distribution: Distribution
    package: str
    suite_packages: tuple[str, ...]


@dataclass(frozen=True)
class Run:
    """What the runner resolved before pytest started."""

    root: Path
    manifest: Manifest


RUN = pytest.StashKey[Run]()


@pytest.fixture(scope="session")
def project_root(request: pytest.FixtureRequest) -> Path:
    return request.config.stash[RUN].root


@pytest.fixture(scope="session")
def manifest(request: pytest.FixtureRequest) -> Manifest:
    return request.config.stash[RUN].manifest


@pytest.fixture(scope="session")
def project(request: pytest.FixtureRequest) -> Project:
    return find_project(request.config.stash[RUN].root)  # decision 12


@pytest.fixture(scope="session")
def subject(project: Project) -> ModuleType:
    # Imported here, not by the runner, so an import error fails a test with its traceback.
    return importlib.import_module(project.package)
```

(`Manifest` and `Project` live in `_manifest.py` and `_discovery.py`; they are shown here to keep the sketch
whole.)

### Decision 8: schema validation

`charter._schema` is a stdlib interpreter of exactly the keywords the manifest schema uses, and raises on any
other keyword, so a schema change that needs a new one fails the kit's tests instead of passing unchecked.
After the fix in [decision 2](#decision-2-role-only-claimants) those are:

- **Annotations, read and ignored:** `$schema` (which must be the 2020-12 URI), `$id`, `title`,
  `description`, `default`.
- **Applicators:** `properties`, `additionalProperties`, `items`, `contains`, `if`, `then`.
- **Assertions:** `type` (`object`, `array`, `string`), `required`, `minItems`, `uniqueItems`, `minLength`,
  `pattern`.

`pattern` is ECMA-262, searched unanchored. Where Python's `re` differs, the interpreter follows ECMA-262 or
refuses: `$` is the end of the string (Python's `\Z`), so `"charter-v1\n"` fails; a pattern with `\d`, `\w`,
`\s`, `\b` or a lookaround raises, because the two dialects read them differently. Errors carry the JSON
Pointer of the offending value.

`jsonschema` is a development dependency only. A differential test runs both over a corpus of manifests,
valid and not, and must agree on every one except the `$` case, which is asserted as a known disagreement so
that a fix upstream shows. The same test checks the schema against the 2020-12 meta-schema, and that
weakening any keyword makes some case pass that should fail.

### Decision 9: the schema in the wheel

The canonical schema stays at `schema/manifest-v1.schema.json`, where 0001 put it and other languages will
look. The kit ships a copy at `src/charter/manifest-v1.schema.json`, read with `importlib.resources`. A test
fails unless the two are byte-identical, so editing one copy fails CI. A file inside the package works both
editable and from the wheel (V9).

### Decision 10: the claimant's pytest configuration is ignored

A run reads the kit's configuration and nothing of the claimant's:

```python
from pathlib import Path

KIT_INI = Path(__file__).with_name("pytest.ini")


def pytest_args(suites: dict[str, Path], root: Path) -> list[str]:
    return [
        *(str(path) for path in suites.values()),  # directories, never --pyargs (V1, V2)
        "-c",
        str(KIT_INI),  # the claimant's [tool.pytest.ini_options] is never read
        "--rootdir",
        str(root),  # node ids relative to the claimant
        "--noconftest",  # no conftest.py from anyone (V2, V4, N1)
        "--disable-plugin-autoload",  # no pytest11 plugin from the claimant's environment
        "-p",
        "no:cacheprovider",  # nothing written to the claimant's tree
    ]
```

`PYTEST_ADDOPTS` and `PYTEST_PLUGINS` are removed from the environment for the call and restored after it
(N2). The kit's `pytest.ini` sets `xfail_strict = true` and `addopts = -rfEsxX`, so every outcome that fails
the verdict is named in pytest's summary. The claimant's coverage, filters, markers and plugins have no effect.

What this costs a definer: a suite can't have a `conftest.py` or rely on a third-party pytest plugin. Its
fixtures go in its test modules, or in a helper module they import.

### Decision 11: role-contract fixtures

A role contract's suite asks for a fixture by name, as 0001 says. The claimant supplies it in
`tests/charter_fixtures.py`, which the runner loads from its path as a pytest plugin, so `tests/` needn't be a
package. It isn't a conftest: nothing else in `tests/` is loaded, and no hook in the claimant's conftests
runs. It may supply fixtures only: a module attribute whose name starts with `pytest_` (a hook, or
`pytest_plugins`) is `invalid`, because a hook could drop failing tests unseen, which would be a waiver.

### Decision 12: finding the subject

The subject is the import package named by `[project] name`, normalised: lower-cased, with each run of `-`,
`_` and `.` replaced by `_`. `foo-bar` is `foo_bar`. The runner checks with `importlib.util.find_spec` that it
exists, without importing it, and reads the distribution with `importlib.metadata.distribution`. Either
missing is `not_found`, with the name tried and a hint (`uv sync`; the package's import name must match the
project's name).

### Decision 13: what fails a run

A run passes only when every collected test passed, in every claimed suite. The tally (`charter._tally`)
counts what pytest's exit code doesn't (V6), and the run fails on any of:

- pytest's exit code is not 0;
- a claimed suite collected nothing;
- any test was deselected;
- any report in setup, call or teardown was skipped or failed;
- any collection report that isn't a pass: a module-level `pytest.skip` or `importorskip` drops a whole
  test module while pytest exits 0;
- any xfail or xpass;
- a collected test that never reported a passing call (`--co`, or a run cut short).

```python
"""charter/_tally.py: the verdict pytest's exit code doesn't give (a sketch)."""

from pathlib import Path

import pytest


class Tally:
    def __init__(self, suites: dict[str, Path]) -> None:
        self.suites = suites
        self.collected: dict[str, set[str]] = {name: set() for name in suites}
        self.passed: set[str] = set()
        self.problems: list[str] = []

    def pytest_deselected(self, items: list[pytest.Item]) -> None:
        self.problems += [f"deselected: {item.nodeid}" for item in items]

    def pytest_collectreport(self, report: pytest.CollectReport) -> None:
        if report.outcome != "passed":
            self.problems.append(f"{report.outcome} while collecting: {report.nodeid}")

    def pytest_collection_finish(self, session: pytest.Session) -> None:
        for item in session.items:
            owners = [n for n, d in self.suites.items() if item.path.is_relative_to(d)]
            if not owners:
                self.problems.append(f"outside every claimed suite: {item.nodeid}")
            for name in owners:
                self.collected[name].add(item.nodeid)

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        if hasattr(report, "wasxfail"):
            self.problems.append(f"xfail or xpass: {report.nodeid}")
        elif report.outcome != "passed":
            self.problems.append(f"{report.outcome} in {report.when}: {report.nodeid}")
        elif report.when == "call":
            self.passed.add(report.nodeid)

    def verdict(self, exit_code: int) -> list[str]:
        """Every reason the run fails; empty means it passes."""
        reasons = list(self.problems)
        if exit_code != 0:
            reasons.append(f"pytest exited {exit_code}")
        for name, ids in self.collected.items():
            if not ids:
                reasons.append(f"{name}: collected nothing")
            reasons += [f"{name}: no passing call: {i}" for i in sorted(ids - self.passed)]
        return reasons
```

### Decision 14: the command

`uv run python -m charter [--help] [--version]`. It takes no other flag and no argument: the manifest is the
only input, so no invocation can run less than is claimed. There is no console script. pytest is a run-time
dependency, at least 8.4 for `--disable-plugin-autoload`. pytest's report goes to stdout; the kit's own
lines, including each reason from the verdict, go to stderr as `error: <what failed>: <why>`, with a hint
line where there is a fix.

Exit codes come from the category of the `CharterError` raised. This table is their definition; it matches
the draft CLI spec, a separate project:

| Code | When | Category |
|---|---|---|
| 0 | Every claimed suite ran and every collected test passed | n/a |
| 1 | The verdict found a reason to fail, collection errors included; `tests/charter_fixtures.py` or a suite's parent package raises on import; the kit failed unexpectedly | `failed` |
| 2 | An unknown flag or an argument | `invalid`, from the command line |
| 3 | No `[tool.charter]`; a manifest the schema rejects; `record` outside the root; a suite entry point that isn't a package; a reserved fixture name or a `pytest_` name in the fixtures module; `pyproject.toml` that isn't valid TOML or has no `[project] name` where one is needed | `invalid`, from configuration |
| 4 | No `pyproject.toml` up to `/`; a claimed suite not installed; the subject or its distribution not found | `not_found` |
| 5 | Two installed distributions offer the same identifier | `conflict` |
| 130 | Ctrl-C | `interrupted` |

pytest exits 2 both for Ctrl-C and for collection errors, so the exit code can't tell them apart: the tally
notes a `pytest_keyboard_interrupt` whose exception type is exactly `KeyboardInterrupt`, and only that gives
130. `interrupted` is not a `CharterError` category, which clause 6 limits to five: the command line sets 130
itself.

`--help` goes to stdout and exits 0; `--version` prints `charter <kit version>` and exits 0.

### Decision 2: role-only claimants

0001 says a project that isn't a module can claim `config-v1`, but the schema requires `record` and a
`charter-vN` entry of everyone. The schema changes so that `record` is required only when a `charter-vN` is
claimed, and the `contains` that demanded one goes. `minItems: 1` takes its place, so an empty claim is still
rejected. The changed parts:

```json
{
  "properties": {
    "contracts": {
      "type": "array",
      "items": {"type": "string", "pattern": "^[a-z][a-z0-9]*(-[a-z0-9]+)*-v[1-9][0-9]*$"},
      "minItems": 1,
      "uniqueItems": true
    }
  },
  "required": ["contracts"],
  "if": {
    "required": ["contracts"],
    "properties": {"contracts": {"contains": {"pattern": "^charter-v[1-9][0-9]*$"}}}
  },
  "then": {"required": ["record"]}
}
```

It only accepts more, so it stays `manifest-v1`. `record`'s description gains "and must not leave the
repository": a pattern can't see a symlink, so every kit checks containment in code (step 2), and this one
does.

### Decision 3: the 0.0.0 rule

A module rendered from the Python template is at `0.0.0` until its first release, and clause 3 wants at least
1.0.0, so its CI couldn't go green before it could release. Clause 3's check passes exactly `0.0.0` as
unreleased, and any other version below 1.0.0 fails. The version is read from the installed distribution's
metadata, not from `pyproject.toml`.

### Decisions 15 to 18: what the suite assumes of the kit

- **15.** A definer's suite subpackage isn't bound by clauses 4 to 8, or clause 8 would fail every definer
  for importing pytest. The checks skip `project.suite_packages`.
- **16.** Clause 2's snapshot is required, at `charter-surface.json` in the claimant's root. Tightening it
  later is a major.
- **17.** "SemVer" in Python means three integers, with PEP 440 suffixes allowed.
- **18.** `__main__.py` is scanned and never imported (V13); warnings are exempt from clause 6;
  `TYPE_CHECKING` imports are exempt from clause 8; threads are detected with an audit hook; there are no
  waivers.

## Alternatives considered

- **`jsonschema` at run time** (8). Four packages, one compiled, in every claimant's lock file, and it
  still accepts `"charter-v1\n"` (V10). Kept as a dev-only oracle.
- **`fastjsonschema`** (8). One pure package, but it has no draft 2020-12, and it validates by generating
  and `exec`-ing code.
- **Checking the three fields by hand, without the schema** (8). A second definition of the manifest that
  drifts from the one other languages read. The interpreter reads the schema itself.
- **One copy of the schema, inside `src/charter/`** (9). The spec's file would move into one language's
  package, and back out at the split.
- **Hatch `force-include` of `schema/`** (9). Breaks under `uv sync`'s editable install (V9).
- **A symlink, or a build hook that copies the file** (9). A symlink depends on how the wheel is built and
  the platform; a hook is build code to own for one file. A copy and a test are simpler.
- **`pytest --pyargs`, as 0001 wrote** (10). Reads the claimant's configuration: a template claimant fails on
  its coverage floor with every test passing (V1), and its conftests load (V2).
- **Honouring the claimant's configuration** (10). Its coverage floor, warning filters, plugins and `-k`
  decide the verdict, and differ per claimant.
- **`--confcutdir` at the suites' common directory** (10). Leaks the claimant's root
  conftest whenever a suite is under that root (N1).
- **pytest in a subprocess with a clean environment** (10). The fixtures' values would have to be serialised
  across, and the kit's own tests would lose coverage of the run (V11 shows in-process works).
- **One `pytest.main` per suite** (10). Allows a conftest per suite, at the cost of several sessions sharing
  one `sys.modules`, and several reports to merge.
- **Role fixtures in the claimant's `conftest.py`**, as 0001 wrote (11). They reach a site-packages suite only
  by accident of rootdir (V4), and loading conftests brings back the claimant's hooks.
- **A `[tool.charter]` key naming the fixtures module** (11). A cross-language schema field for one language's
  test mechanism. A fixed path needs no configuration.
- **An entry-point group for claimant fixtures** (11). Would ship test fixtures in the claimant's wheel.
- **Mapping the distribution to its package with `importlib.metadata`** (12). Fails for editable installs
  (V8), which is how every claimant runs in CI.
- **A `package` key in `[tool.charter]`, or reading the build backend's config** (12). A schema field no module
  needs yet; build-backend-specific parsing. Revisit when a real module's import name differs.
- **Trusting pytest's exit code** (13). Exit 0 on an empty suite, deselection, `--co` and an xpass (V6).
- **Failing only on a skip**, as 0001 wrote (13). Misses the other four.
- **A `charter` console script** (14). A PyPI package already installs a `charter` command (0001, question 6).
- **Flags to select suites or tests** (14). Would let CI run less than is claimed.
- **pytest as an optional extra** (14). Every claimant would add it, and forgetting it fails at run time.
- **Exit codes 0 to 4 only** (14). A duplicate suite is a conflict, which the CLI spec
  gives 5, and Ctrl-C is 130; squeezing them into 1 loses what an agent can act on.
- **Striking 0001's role-contract sentence instead of fixing the schema** (2). Removes the pilot claim of
  `config-v1` by a project that isn't a module.
- **Passing every 0.x version, or none** (3). Passing every 0.x lets a module release under 0.x for others to
  pin, which clause 3 exists to stop; none means a new module's CI can't pass before it releases.

## Consequences

- **Easier:** a claimant's verdict depends only on its package, its manifest and the suites it claims, not
  on its pytest or coverage settings. Each known way a run can pass silently has a test.
- **Harder:** definers write suites without `conftest.py` or third-party plugins. The runner briefly edits
  `os.environ` for the pytest call. Two schema copies exist, held together by a test.
- **A claimant's first release must be 1.0.0** (`Release-As: 1.0.0`). A 0.1.0 release fails clause 3 from
  then on.
- **0001 needs change-log rows:** suites are run by directory, not `--pyargs`; role fixtures come from
  `tests/charter_fixtures.py`, not `conftest.py`; the runner fails on any non-pass, not only a skip, and on
  a duplicate suite; the schema change in decision 2; the 0.0.0 rule.
- **Testing.** The kit's tests run the runner in-process (V11), against claimants generated in `tmp_path`.
  Entry points come from hand-written `.dist-info` directories on `sys.path` (V7), so no test builds or
  installs anything, and none touches the network.
- **Rollout:** one pull request for packaging, manifest and discovery, then one for the runner, each with its tests. Nothing
  outside this project depends on the kit until the first module's CI. **Rollback:** revert the PRs; no
  claimant exists yet.
- **Wiki:** API-Reference (the command, exit codes, the four fixtures, `tests/charter_fixtures.py`, the
  kit's version policy); Architecture-Internals (the run, isolation, the interpreter); Troubleshooting
  (every error string); Testing-Guide (how the kit's tests fake a claimant); Security (`record`
  containment; the runner executes the claimant's fixtures module and imports its package).

## Open questions

All four are decided as recommended (2026-12-03).

1. **Exit code 5 for a duplicate suite, and 130 for an interrupt, beyond 0 to 4?**
   *Recommendation: yes.* Both follow the draft CLI spec, and a duplicate is a different
   fix from a missing suite.
2. **Is pytest 8.4 the right floor?** *Recommendation: yes, verified when the dependency is added.* `--disable-plugin-autoload` was
   tried only on 9.2.0, and its first release was recalled, not checked. A lower floor needs
   `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1` set for the call instead.
3. **Is a suite without `conftest.py` acceptable to definers?** *Recommendation: yes.* Fixtures in the test
   modules, or a helper module they import, do the same job, and a suite's own conftest is the one isolation
   gap N1 leaves otherwise. Revisit if a definer's suite can't be written this way.
4. **Does charter claim `charter-v1` itself?** *Recommendation: yes, once the suite can check it*, with this record as its scope
   record and `0.0.0` under decision 3 until its 1.0.0. The runner reads the working directory and edits the
   environment, so `main` has to be listed under `setup` or the check finds it; settle which then.
   The self-check leaves clause 3 out until 1.0.0: a 0.1.0 rehearsal release would fail it.

## Change log

| Date | Change |
|---|---|
| 2026-12-03 | Approved, with its open questions decided as recommended. |
| 2026-12-03 | Decision 2: in the schema's `if`, `contracts` is also `"type": "array"` and `contains` `"type": "string"`, unlike the sketch. Without them a `contracts` that is not an array, or holds a non-string, was also told `'record' is required`. No verdict changes. |
| 2026-12-03 | Decision 11: the fixtures module is also `invalid` with a function marked `@pytest.hookimpl` under any name (pluggy registers `specname=` hooks too), and a reserved name counts through `@pytest.fixture(name=...)`. As written, either let a hook or a reserved fixture through. |
| 2026-12-03 | Fixtures: `subject` turns any `BaseException` but `KeyboardInterrupt` from the import into a failure, so a `pytest.exit()` or skip there fails its tests instead of ending or skipping the run. A `CharterError` from finding the project lazily, in the `project` fixture, exits with its category (4 or 3), as the table has it, not 1. |
| 2026-12-03 | Decision 13: each reason reads `<what failed>: <why>`, as decision 14 asks, not as the sketch words it. A test module calling `sys.exit()` on import is a pytest internal error (exit 3), not a collection report; the exit code fails it. |
| 2026-12-03 | Decision 11 (approved): the fixtures module is also `invalid` with an autouse fixture, or a fixture named as one pytest's own plugins provide (`tmp_path`, `monkeypatch`, `capsys`, ...). Either would act on every test of every suite. The project root is appended to `sys.path` for the run, so the module's imports don't depend on the working directory. |
| 2026-12-03 | Decision 13: `pytest.exit()` anywhere, a teardown included, fails the run, whatever its return code: only an exact `KeyboardInterrupt` reaching `pytest_keyboard_interrupt` is Ctrl-C. Tests are known by file and node id, as two suites outside the root can share node ids, and each reason names its suite. A test file that is itself a symlink belongs to the suite holding the link. A missing project found lazily prints the verdict's reasons before its own error. |
| 2026-12-03 | Decision 10: `pytest.ini` empties `norecursedirs`, whose defaults skipped a suite's `build/`, `dist/`, `venv/`, `*.egg` and dot-directories unseen. `--rootdir` is given relative to the working directory, because pytest expands `$NAME` in it. `--confcutdir` is the root as well as `--noconftest`, not instead of it: without it pytest lists every directory from `/` down to each suite. Python with `-O` or `PYTHONOPTIMIZE` is refused (exit 1), as it strips every `assert`. |
| 2026-12-03 | Decision 13: a test module or `Test*` class that yields no test (an `__init__` or `__new__`, `__test__ = False`), and any `PytestCollectionWarning`, fails the run: pytest only warns, and a suite's warning filter can hide it. A plugin registered while tests run fails it too: a claimant's fixture can reach the plugin manager, and a hook could rewrite a failing report. |
| 2026-12-03 | Decisions 10 and 11: before importing any claimant or definer code, the runner takes the working directory, which `python -m` puts first, off `sys.path` and appends the root, restoring both after; the root no longer beats installed packages. Suite directories are given to pytest relative to the working directory, as it reads `[` and `::` in an argument as a test selection; one that still holds them is refused (exit 1). Every fixture in the fixtures module is checked for autouse, two sharing a name included, and pytest's own fixtures are read from class plugins too (pytest 8.4.0 registers legacypath's as the class). |
| 2026-12-03 | Decisions 13 and 14: a reason another already explains isn't printed: "no passing call" for a test with its own failed, skipped or xfail line, and "pytest: exited 1" when a test failed. stdout is flushed before each of the kit's stderr lines, so that piped output stays in order. No verdict or exit code changes. |
| 2026-12-03 | Decision 3: a static `[project] version` must also equal the installed distribution's, which is still the one checked. |
| 2026-12-03 | Decision 14: a claimant writes clause 2's snapshot with `uv run python -m charter.suite.surface`, run in the project. It takes no argument (`--help` only), finds the root and package as the runner does, imports the package, and writes `charter-surface.json` at the root; it writes nothing, and exits 1, when `__all__` has a problem or the package fails to import, and exits 2, 3 or 4 as the runner does. `python -m charter` still takes no flag, and never writes the file: a check that rewrote its own baseline would pass every change. |
| 2026-12-03 | The kit's version policy: patch, a fix that fails no module that passed; minor, a new suite beside the old or a runner option (which needs its own record first); major, a runner or manifest break, a suite removed, or a v1 check tightened. |
| 2026-12-03 | Open question 4: charter claims `charter-v1` with one setup function, `charter._cli:main`, which reads the environment and passes it down. The surface writer isn't listed: it is in the suite, which clauses 4 to 8 don't bind. The self-check is `tests/unit/suite/test_self.py`. |
| 2026-12-03 | Open question 4, clause 4: `main` keeps reading `os.environ` itself rather than taking a mapping as a parameter: pytest reads `os.environ` directly, so another mapping would lose the run's isolation. The scope record is [0003](0003-charter-scope.md), not this record. |
| 2026-12-03 | Fixtures and decision 14: nothing of the claimant's package is imported in the runner's process until a new process (`charter._probe`, the probe clause 7 reads) has imported every module and reported. If it ended first (`os._exit`, a crash) or ran past 60 seconds, the `subject` fixture, clause 6 and `python -m charter.suite.surface` fail instead of importing: in-process, an `os._exit(0)` ended the run with exit 0 and no verdict, and an import that never ends hung it. One probe serves a run. `__main__.py` is `leave(main)`, not `raise SystemExit(main())`: it flushes and ends with `os._exit`, so a thread left running can't keep the process alive after the verdict, and anything `main` lets escape exits 1. The surface command ends the same way. |
| 2026-12-03 | Decisions 10 and 11: only the entry `python -m` or `-c` put first is taken off `sys.path`, not a later one equal to the working directory: an editable install puts `src/` there, and run from `src/` the package wasn't found (exit 4). The surface command too. pytest registers a new module holding only the vetted fixtures, not the claimant's module, so nothing its `__getattr__` offers is registered. |
| 2026-12-03 | Decision 14: an exception from claimant or definer code (the fixtures module, a suite's parent, the subject) or reaching `main()` is described by `charter._errors.describe`, which names its type alone when its message raises. Unguarded, a `SystemExit` whose `__str__` raised itself escaped `main()` and ended the process with exit 0. |
| 2026-12-03 | Run steps 3 and 5: a suite's parent packages and `tests/charter_fixtures.py` go through the same import gate before the runner imports them; one that ends its process or never ends its import fails the run (exit 1), where an `os._exit(0)` there ended it with exit 0. The probe's script stays in `charter/suite/`, run by its path: it reads the root logger, which clause 5 would find in the kit. |
| 2026-12-03 | After review: `leave` exits as usual, so exit hooks, finalizers and coverage's data run; `os._exit` only while a thread that isn't a daemon is running. Clause 6 imports nothing more once the gate refused, where naming a base could still import a module. `sys.path` also loses a relative entry that is the working directory (an empty or `.` PYTHONPATH part). The probe and the source model list modules with one walk, `charter._probe.module_files`. |
