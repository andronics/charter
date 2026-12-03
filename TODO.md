# TODO

Short-lived working list. Bugs and features with discussion belong in GitHub issues; this file is for what
the team (and its AI assistants) should know at a glance.

## Open

Progress on [0001](docs/design/0001-module-charter.md), in order:

- [x] 0001 approved and its amendments recorded
- [x] First pull request reviewed and merged
- [x] [Record 0002](docs/design/0002-python-kit.md), the Python kit, approved
- [x] Kit: manifest check, suite discovery
- [x] Kit: runner (fixtures, verdict, isolated pytest call, `python -m charter`)
- [x] Prove the kit on a scratch module rendered from the templates (done 2026-12-03)
- [ ] Suite: a check for each clause, then an adversarial review (of the runner too: its
  second round of review fixes wasn't reviewed again)
  - [x] Foundation: conforming claimant builder and harness (`tests/unit/suite/`)
  - [x] Clause 1; clause 7, source half
  - [x] Clauses 4 and 5; clause 8, import walk
  - [x] Clause 8: map any distribution (and editable installs) to its import names, so that one unmapped
    dependency no longer hides undeclared imports; cycles
  - [x] Clauses 3 and 6
  - [x] Clause 7, import half; clause 2, with the `charter-surface.json` format and `python -m charter.suite.surface`
  - [x] Adversarial findings in clauses 2 (annotations), 5 (other loggers) and 8 (kit as a requirement)
  - [x] Self-check, the suite's test inventory and [the review checklist](docs/charter-v1-review.md)
  - [x] Adversarial review, the runner's process: the import probe gates every in-process import, the
    command ends with `os._exit`, guarded error descriptions, platform-only modules, newer Pythons'
    standard library names, a dependency's warnings, the bytecode cache, running from `src/`
  - [ ] Open from it: a suite's parent package and `tests/charter_fixtures.py` are still imported in-process
    ungated (an `os._exit(0)` there still ends the run with exit 0)
- [ ] At 1.0.0: add clause 3 to the self-check (`tests/unit/suite/test_self.py`)
- [x] Replace every `<!-- guidance -->` comment in docs/wiki/ (a Release PR is blocked until then)
- [ ] Rehearsal release 0.1.0 (maintainer)
- [ ] First modules (secrets, settings), then 1.0.0 (maintainer)
- [ ] Later modules and consumer migration

Waiting on the maintainer: the wiki's first page; whether to file the template requests (a
Dependabot ignore hook for git pins, a spec-only overlay).

## Decided against (don't re-propose without reading this first)

<!-- One line each: the idea, why not, and a link to the issue, PR or design record. For example:
- Helm chart: kustomize base + Flux overlays cover our clusters; a chart doubles the maintenance (design 0003).
-->

- charter's `main` taking the environment or working directory as a parameter: pytest reads the process's own, so another value would lose the run's isolation or not move the run ([0003](docs/design/0003-charter-scope.md)).
- A shared base class or helper package that every module imports: every consumer would take its releases
  (CRP) ([0001](docs/design/0001-module-charter.md)).
- A shared `errors` package with a category enum: secrets would gain a dependency, and a new category would
  release every module ([0001](docs/design/0001-module-charter.md)).
- Reading an error's `category` from the instance: the suite can't build a module's errors, so the rule could
  only be reviewed ([0001](docs/design/0001-module-charter.md)).
- Requiring every raised error to be exported: grows each surface with names nobody catches, and "raises"
  can't be read from code ([0001](docs/design/0001-module-charter.md)).
- The CLI spec's `usage` and `config` as categories: a module can't know where a value came from
  ([0001](docs/design/0001-module-charter.md)).
- A `module.toml` beside the package manifest: two copies of a version drift
  ([0001](docs/design/0001-module-charter.md)).
- Modules declaring the library's `Setting`s: every module would depend on one engine, and nested records
  couldn't feed them ([0001](docs/design/0001-module-charter.md)).
- Exempting the settings and logging modules whole from clauses 4 and 5: they could read or configure anything
  at import ([0001](docs/design/0001-module-charter.md)).
- An auto-loaded pytest plugin: its tests would appear in every environment the kit is installed in
  ([0001](docs/design/0001-module-charter.md)).
- Suites listed by import path in each claimant: moving a suite breaks claimants, and a forgotten suite fails
  nothing ([0001](docs/design/0001-module-charter.md)).
- "Secrets at the bottom" and "nothing depends on the pipeline" in clause 8: true of two modules, so they go
  in scope records ([0001](docs/design/0001-module-charter.md)).
- `charter` for the spec and `conform` for the kit: a name to divide at the split, and kit tags unreadable as
  charter versions ([0001](docs/design/0001-module-charter.md)).
- An Obsidian vault template as the overlay: it renders a vault with its own record format
  ([0001](docs/design/0001-module-charter.md)).
- One repository of separately versioned modules: templates render one package each, and atomic cross-module
  changes had no use ([0001](docs/design/0001-module-charter.md)).
- Nested-record configuration in the settings module: it changes with an application's domain, not its
  deployment (CCP) ([0001](docs/design/0001-module-charter.md)).
- Separate spec and kit projects before the split: no spec-only overlay passes the checks, and it is an empty
  release line (REP) ([0001](docs/design/0001-module-charter.md)).
- Modules starting at 0.x: a breaking change and a feature bump the same number
  ([0001](docs/design/0001-module-charter.md)).
- `jsonschema` or `fastjsonschema` at run time: four packages in every claimant, or no draft 2020-12 ([0002](docs/design/0002-python-kit.md)).
- Checking the manifest fields by hand: a second definition that drifts from the schema
  ([0002](docs/design/0002-python-kit.md)).
- One schema copy inside `src/charter/`, force-include, a symlink or a build hook: moves the spec into one language, breaks editable installs or adds build code ([0002](docs/design/0002-python-kit.md)).
- `pytest --pyargs` or honouring the claimant's pytest config: its coverage floor, filters and conftests decide the verdict ([0002](docs/design/0002-python-kit.md)).
- `--confcutdir` instead of `--noconftest`: leaks the claimant's root conftest
  ([0002](docs/design/0002-python-kit.md)).
- pytest in a subprocess, or one `pytest.main` per suite: serialised fixtures and lost coverage, or several reports to merge ([0002](docs/design/0002-python-kit.md)).
- Role fixtures in `conftest.py`, a manifest key or an entry point: unreliable, a cross-language field, or test code in the wheel ([0002](docs/design/0002-python-kit.md)).
- Finding the package through `importlib.metadata`, a `package` key or the build config: fails when editable, or a field no module needs yet ([0002](docs/design/0002-python-kit.md)).
- Trusting pytest's exit code or failing only on skips: empty suites, deselection and xpass pass silently ([0002](docs/design/0002-python-kit.md)).
- A `charter` console script, selection flags or pytest as an extra: a name clash, CI running less than claimed, or run-time failures ([0002](docs/design/0002-python-kit.md)).
- Passing every 0.x version, or none: pinnable 0.x releases, or no CI before the first release ([0002](docs/design/0002-python-kit.md)).
