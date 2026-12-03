# TODO

Short-lived working list. Bugs and features with discussion belong in GitHub issues; this file is for what
the team (and its AI assistants) should know at a glance.

## Open

Progress on [0001](docs/design/0001-module-charter.md), in order:

- [x] 0001 approved and its amendments recorded
- [ ] First pull request reviewed and merged (maintainer)
- [ ] Record 0002, the Python kit: drafted, goes in its own pull request
- [ ] Kit: manifest check, suite discovery, runner
- [ ] Prove the kit on a scratch module rendered from the templates
- [ ] Suite: a check for each clause, then an adversarial review
- [ ] Replace every `<!-- guidance -->` comment in docs/wiki/ (a Release PR is blocked until then)
- [ ] Rehearsal release 0.1.0 (maintainer)
- [ ] First modules (secrets, settings), then 1.0.0 (maintainer)
- [ ] Later modules and consumer migration

Waiting on the maintainer: repository ruleset and wiki; whether to file the template requests (a
Dependabot ignore hook for git pins, a spec-only overlay).

## Decided against (don't re-propose without reading this first)

<!-- One line each: the idea, why not, and a link to the issue, PR or design record. For example:
- Helm chart: kustomize base + Flux overlays cover our clusters; a chart doubles the maintenance (design 0003).
-->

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
