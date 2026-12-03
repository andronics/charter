# charter

[![CI](https://github.com/andronics/charter/actions/workflows/base-ci.yml/badge.svg)](https://github.com/andronics/charter/actions/workflows/base-ci.yml)
[![Release](https://img.shields.io/github/v/release/andronics/charter?sort=semver)](https://github.com/andronics/charter/releases)

The rules every shared module meets, and the tests that prove a module conforms

A shared module's boundaries (what it exports, how it is configured, how it reports errors, what it
depends on) are cheap to decide and expensive to undo. charter states them once, as ten obligations, and
`python -m charter` runs the tests that show whether a Python module meets them.

## Quick Start

In a module's `pyproject.toml`, claim the charter and add the kit as a development dependency, pinned to a
git tag or commit:

```toml
[tool.charter]
contracts = ["charter-v1"]
record = "docs/design/0001-scope.md"

[dependency-groups]
dev = ["charter @ git+https://github.com/andronics/charter@<tag or commit>"]
```

```sh
uv run python -m charter.suite.surface   # write charter-surface.json, then commit it
uv run python -m charter                 # run the claimed suites
```

The full walk-through is in the wiki's [Quick Start](https://github.com/andronics/charter/wiki/Quick-Start).

## Documentation

Everything is in the **[wiki](https://github.com/andronics/charter/wiki)**. Its source is [`docs/wiki/`](docs/wiki/), in this
repository, reviewed with the code.

- [Introduction](https://github.com/andronics/charter/wiki/Introduction): what it is and how it works
- [API Reference](https://github.com/andronics/charter/wiki/API-Reference): the public API
- [Troubleshooting](https://github.com/andronics/charter/wiki/Troubleshooting) and [FAQ](https://github.com/andronics/charter/wiki/Frequently-Asked-Questions)
- [Contributing](https://github.com/andronics/charter/wiki/Contributing) and [Release Process](https://github.com/andronics/charter/wiki/Release-Process)

## For AI assistants

Built with AI assistants; every change gets human review. **[AGENTS.md](AGENTS.md) and
[.agents/stack.md](.agents/stack.md) are the only instruction files** (stack, commands, rules, definition of
done, docs map). Read them instead of this README.

| Assistant | Entry point |
|---|---|
| Claude Code | [CLAUDE.md](CLAUDE.md) (imports both) + [.claude/settings.json](.claude/settings.json) |
| Codex, Cursor, Copilot coding agent | AGENTS.md, natively ([Copilot](.github/copilot-instructions.md), [Cursor](.cursor/rules/project.mdc) pointers) |
| Gemini CLI | [GEMINI.md](GEMINI.md) (imports both) |
| Chat without repo access | [docs/ai/prompts.md](docs/ai/prompts.md), "Context for a chat assistant" |

Humans: kick-off prompts are in [docs/ai/prompts.md](docs/ai/prompts.md), and the review checklist in
[docs/ai/review-checklist.md](docs/ai/review-checklist.md).

## Development

```sh
uv sync                           # Python >= 3.13, dev tools included
uv run pytest                     # tests (80% coverage floor)
uv run ruff check && uv run mypy  # lint and type check
```

New project? Fill in `.github/repository.toml` (the description, `homepage` = the wiki, `topics`), then run
`python3 scripts/repo-metadata.py` to set GitHub's About box from it; CI warns when the two drift.

The workflow is: a branch, Conventional Commit PR titles, squash merge. Releases are automated by
release-please. See [Contributing](https://github.com/andronics/charter/wiki/Contributing).

This project was generated from [template-base](https://github.com/andronics/template-base) and
[template-python](https://github.com/andronics/template-python). Template
fixes arrive as a weekly *Template update* PR per template.

## License

Released into the public domain under the [Unlicense](LICENSE).
