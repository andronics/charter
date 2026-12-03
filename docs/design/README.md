# Design records

Why the code is the way it is. Copy [0000-template.md](0000-template.md) to `NNNN-short-title.md` before a
new feature, a new dependency, or a public-interface change, and add a line below. Status moves Proposed →
Approved (by a human) → Implemented; supersede an implemented record with a new one, never rewrite it.
Amend an approved record by adding a dated row to its Change log, never by rewriting its decision; a
change to the decision itself is a new record that supersedes it.

**Index:** read this first, then open only the records relevant to your task. CI checks that every record is listed.

| # | Title | Status | Decision in one line |
|---|---|---|---|
| [0001](0001-module-charter.md) | The module charter, v1 | Approved | Layer 2's founding document: what a module is (one reason to change, reusable without taking what you don't need); membership by a manifest, a scope record and passing the charter's suite; ten obligations, each with what it prevents and the principle it serves; what is left to Layer 1 and to the constitution; and how the charter may change. The spec and the Python kit start as one project |
| [0002](0002-python-kit.md) | The Python kit | Approved | `uv run python -m charter` checks the manifest against the schema, finds each claimed suite by entry point and runs them in one pytest call isolated from the claimant's settings; anything but every test passing fails |
| [0003](0003-charter-scope.md) | charter's scope | Proposed | charter's scope record: one reason to change (what membership of the charter takes, and proving it), what it owns and doesn't, its one setup function and its one dependency, pytest |
