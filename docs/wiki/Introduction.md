# Introduction

## What it is

A shared module is reused by programs its author doesn't see. What it exports, how it is configured, how
it reports errors and what it depends on are each decided once and then copied into every consumer, so a
poor choice is expensive to undo. charter fixes those decisions once, for every shared module.

It is two things in one project:

- **The charter:** [design record 0001](https://github.com/andronics/charter/blob/main/docs/design/0001-module-charter.md). A module is a unit with
  one reason to change that anyone can reuse without taking what they don't need. Ten obligations follow,
  each with what it prevents. A module claims them as `charter-v1`.
- **The Python kit:** `python -m charter`, which runs the tests for whatever a project claims.

A module meets the charter by its shape, never by importing or subclassing shared code: the kit is a
development dependency, and a conforming module has no run-time dependency on it. It isn't a framework, a
base class or a helper library, and it implements no module.

## How it works

Membership takes three things: a manifest (`[tool.charter]` in `pyproject.toml`), a scope record that gives
the module's one reason to change, and a pass from the charter's suite.

```mermaid
flowchart LR
    M["[tool.charter] in the module"] --> K["python -m charter"]
    D["definer's distribution: suite, by entry point"] --> K
    K --> P["one isolated pytest run"]
    S["the module's installed package and source"] --> P
    P --> V["verdict and exit code"]
```

The kit checks the manifest against its schema, finds each claimed suite by its `charter.suites` entry point
and runs them all in one pytest call that ignores the project's own pytest settings. It passes only if every
collected test passed: nothing can be skipped, deselected or waived. Whoever defines a contract publishes
its suite; whoever claims it runs it.

`charter-v1`'s suite tests clauses 1 to 8. Clause 9 (the suites run, none skipped) is the runner's own
behaviour, and running it in CI is up to you. Clause 10 (splitting API from implementation) isn't tested.
Much of each clause can't be tested either, so a pass is necessary for membership and not a substitute for
review: [API Reference](API-Reference#what-charter-v1-checks) lists what each check does and doesn't see.

More: [API Reference](API-Reference) for the interface, [Architecture Internals](Architecture-Internals) for
how a run works.

## When not to use it

- **Languages other than Python.** The manifest's schema is language-neutral, but only the Python kit
  exists, and the obligations were tested only in Python.
- **Programs limited to the standard library** can't import a shared module at run time. They can still use a
  kit as a development dependency.
- **Application code.** The charter is for shared modules. Its rules (no reading the environment outside a
  setup function, no logging configuration) are wrong for an application, which is where those things belong.
- **Boundaries between processes or systems.** HTTP interfaces, file formats, events and command lines are
  left to their own standards, such as OpenAPI and JSON Schema.
- **A security boundary.** The kit runs the claimant's code and the suites' code. It is not a sandbox: see
  [Security](Security).
- **Finer error categories.** There are five. "Permission denied" folds into `failed` and "timed out" into
  `unavailable`.
