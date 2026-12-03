# Security

## Threat model

The kit protects one thing: the honesty of a verdict, against accidents and against a project's settings.
A run shouldn't pass because a test was skipped, a hook hid a failure or a stray directory stood in for a
package.

It doesn't protect the machine it runs on. It opens no port, serves nothing and makes no network call of its
own, but it executes code: the suites, their parent packages, the claimant's package and its
`tests/charter_fixtures.py`. A malicious one of these can do anything the user running the kit can, and can
forge a pass. So can a compromised kit or dependency, in every claimant's CI. Out of scope: sandboxing, and
defending a verdict against code written to defeat it.

## What the kit trusts

The kit isn't a sandbox: run it only on a project and dependencies you would run tests from.

- **`record`** must resolve, symlinks followed, to a path inside the project root, so a manifest can't point
  the kit at a file elsewhere.
- **Suites** come from installed distributions that name them in `charter.suites`. Finding one imports its
  parent package, so that package's code runs, in the runner's process only after a new process imported
  it and reported, as with the claimant's package. Two distributions offering one identifier is an error, not a
  choice.
- **The claimant's package** is located without being imported, with one exception: for a definer claiming
  its own suite, that package is the suite's parent, so discovery imports it and its code runs. The
  `subject` fixture imports it when a suite asks, and `charter-v1` does, as it imports each module a
  `setup` entry names and, for clause 6, every module but `__main__` and its own suites. Clause 7 runs
  every module of the package in a new Python process with an empty environment first, and nothing is
  imported in the runner's process unless that one reported: an `os._exit` or an import that never ends
  fails the tests instead of ending or hanging the run. That process is no sandbox, and the gate doesn't
  make the in-process import one: code that behaves differently there still runs.
  `python -m charter.suite.surface` imports the package, through the same gate, to write the snapshot.
- **`tests/charter_fixtures.py`** is executed: it is the claimant's code, run first in a new process through
  the same gate. It may define fixtures a suite asks
  for by name only, so that no hook, autouse fixture or replacement of a pytest fixture of the claimant's can
  drop, rewrite or weaken a failing test; that check reads the module's names and is not a sandbox. pytest
  is given a new module holding only those fixtures, so nothing the module offers through `__getattr__` is
  registered. A plugin registered while tests run fails the run.
- **`sys.path`:** `python -m` puts the working directory first, ahead of every installed package. The runner
  takes that entry (not a later equal one, which an editable install put there) off before importing any claimant or definer code and appends the project root instead, so a
  stray directory can't stand in for a suite, the subject or a helper, and an installed package wins over a
  directory of the same name in the root. Both are restored after the run.
- **Not a sandbox:** the claimant's package and fixtures module run in the runner's process. Code there
  that patches the kit itself, or calls `os._exit(0)`, can still forge a pass; review them as you would
  their tests.
- **Assertions** must be on: Python with `-O` or `PYTHONOPTIMIZE` is refused, as it would pass every check.
- **The claimant's pytest setup** isn't trusted with the verdict: its configuration, conftest files, plugins,
  `PYTEST_ADDOPTS` and `PYTEST_PLUGINS` are ignored. The runner removes those two variables from the process
  environment for the pytest call and restores them after it.
- **Exits:** a `sys.exit(0)`, `pytest.exit()` or skip in code the kit imports or runs is a failure, never a
  pass.

## Secrets

- The kit needs no credential, and reads, logs and stores none.
- The code it runs shares its process environment, CI secrets included, and pytest's report can print values
  from a failing test. Give the CI step that runs it no secret it doesn't need. Of the processes it uses,
  only clause 7's import process starts with an empty environment.
- No check proves a module keeps secrets out of its messages and log records (clauses 5 and 6): test that in
  the module, with a sentinel value.
- CI scans every commit with gitleaks, and secrets in history fail the build.

The repository's workflows can use these, besides the `GITHUB_TOKEN` GitHub issues to each job:

| Secret | What it grants |
|---|---|
| `RELEASE_APP_PRIVATE_KEY` | Tokens of the release GitHub App (`RELEASE_APP_CLIENT_ID`): release and tag-check PRs, and template updates when there is no update App |
| `UPDATE_APP_PRIVATE_KEY` (older name `PIN_BUMP_APP_PRIVATE_KEY`) | Tokens of the template-update App: contents, pull requests and workflows, write |

To rotate one, generate a new private key in that App's settings, replace the secret with it, then delete the
old key in the App.

## Hardening

- **Supply chain:** dependencies are pinned in the lock file and updated weekly by Dependabot. GitHub Actions are pinned to commit SHAs.
- **Run-time dependencies:** the kit has one, pytest.
- **Input:** `[tool.charter]` is checked against the shipped schema, which allows no unknown key; `record` is
  contained in the project; a suite's entry point must be a dotted package name. There is no authentication
  or rate limiting: the kit is a local command.
- **For claimants:** pin the kit to a commit if it must not change under you (a tag can be moved), commit the
  lock file, and run with `uv run --locked`.

### Dependency update bots

A claimant installs the kit from its git URL, not from PyPI. Dependabot can't update a pin to a GitHub tag
from the repository: it looks the bare name `charter` up on PyPI instead, so it could offer an unrelated
package published there under that name. Accepting it would replace the kit with someone else's code, and run
it in your CI.

- Close any Dependabot PR that changes `charter`, and move the pin yourself.
- If `.github/dependabot.yml` is yours to edit, add `ignore: [{dependency-name: charter}]` to its `uv` entry.
- Where a project template owns that file, the template can't yet ignore the name: until it can, closing the
  PR is the safeguard.

Projects with the template's weekly *Tag check* get the real update from the repository's tags instead: see
[Release Process](Release-Process#dependencies-pinned-to-a-git-tag).

## Reporting a vulnerability

Report privately through [GitHub security advisories](https://github.com/andronics/charter/security/advisories/new), never in a public issue.
