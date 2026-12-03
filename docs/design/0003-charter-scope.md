# 0003: charter's scope

<!-- Add a line for this record to the index in docs/design/README.md (CI checks). -->

Status: Approved
Date: 2026-12-03
Authors: Stephen Cox

## Context

charter claims `charter-v1` itself ([0002](0002-python-kit.md), open question 4), and clause 1 of
[0001](0001-module-charter.md) asks each module for one record giving its single reason to change, what
it owns, what it doesn't, its setup functions and each third-party dependency with its reason. 0002 was
to be that record, but it records how the kit is built and states no scope.

## Decision

This is charter's scope record, named by `[tool.charter] record`.

**Reason to change:** what it takes for a module to be a member of the charter, and to prove it.

**It owns:**

- The module charter and the manifest's schema ([0001](0001-module-charter.md)).
- The Python kit ([0002](0002-python-kit.md)): `python -m charter`, `charter-v1`'s suite,
  `python -m charter.suite.surface` and the exports `CharterError`, `Manifest` and `Project`.
- The list of what the suite leaves to a reviewer ([checklist](../charter-v1-review.md)).

**It doesn't own:**

- Any role contract, such as `config-v1`, or its suite: whoever defines it does.
- Any module, its scope record or its CI.
- Any run-time code of a module: conformance is by shape, and nothing depends on a kit.
- The Layer 1 standards, the CLI spec or the wider rulebook for agents (0001, part 4).
- A kit for another language.

The spec and the Python kit change for different reasons and share this project until the split 0001
sets: the first TypeScript kit, or a spec-only overlay.

**Setup functions:** `charter._cli:main`, the command. It reads the environment, takes pytest's variables
out of it for the run and puts them back. It reads `os.environ` itself, not a parameter: pytest reads
`os.environ` directly, so another mapping would lose the run's isolation. `python -m charter.suite.surface`
isn't listed: it is in the suite charter publishes, which clauses 4 to 8 don't bind.

**Third-party dependencies:**

| Dependency | Why |
|---|---|
| `pytest>=8.4` | Suites are pytest tests and the runner calls pytest. 8.4 added `--disable-plugin-autoload`, which keeps a claimant's plugins out of the verdict |

## Alternatives considered

- **0002 as the scope record.** A record of how the kit is built, which grows with each of its decisions
  and gives no reason to change.
- **Passing the environment into `main`.** pytest would still read `os.environ`, so a caller's mapping
  would be isolated and the run would not.

## Consequences

- **Easier:** a diff can be held against one reason to change.
- **Harder:** a new dependency or setup function changes this record too.
- **Known shortfall:** on review, `main` doesn't take its sources as parameters (checklist R4.2).
- **Split:** each of the two projects then needs its own scope record.
- **Wiki:** Architecture-Internals names this record.

## Open questions

Decided as recommended (2026-12-03).

1. **Does `main` take the working directory as a parameter?** It reads `Path.cwd()` itself and passes
   it down; nothing else reads it. *Decided: no:* pytest resolves relative paths against the process's
   working directory, so a different value would not move the run, as with the environment.

## Change log

Each amendment after approval, as one dated row. A change to the decision itself is a new record.

| Date | Change |
|---|---|
| 2026-12-03 | Approved, with its open question decided as recommended. |
