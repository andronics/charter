# API Reference

## Public API

Three names are exported from `charter`. Importing it loads neither pytest nor the suite. The kit is being
built to [design record 0002](https://github.com/andronics/charter/blob/main/docs/design/0002-python-kit.md):
it can check a manifest and find suites, but **it can't run them yet**, and no public function does either. The
types are public so that a suite can annotate its fixtures.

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

The public API follows [semantic versioning](https://semver.org/): breaking changes only in a major release (a minor one before 1.0), and they're announced in the CHANGELOG.

<!-- guidance: anything experimental or deprecated, and its removal plan. -->
