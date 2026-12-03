# Security

## Threat model

<!-- guidance: what this protects, from whom, and what is out of scope. What's exposed (ports, endpoints), who should be able to reach it, what it trusts (headers, upstreams, input files), and what an attacker gains if it is compromised. -->

## What the kit trusts

The kit isn't a sandbox: run it only on a project and dependencies you would run tests from.

- **`record`** must resolve, symlinks followed, to a path inside the project root, so a manifest can't point
  the kit at a file elsewhere.
- **Suites** come from installed distributions that name them in `charter.suites`. Finding one imports its
  parent package, so that package's code runs. Two distributions offering one identifier is an error, not a
  choice.
- **The claimant's package** is located without being imported, with one exception: for a definer claiming
  its own suite, that package is the suite's parent, so discovery imports it and its code runs. The
  `subject` fixture imports it when a suite asks, and `charter-v1` does, as it imports each module a
  `setup` entry names and, for clause 6, every module but `__main__` and its own suites.
  `setup` entry names. Clause 7 runs every module of the package in a new Python process with an
  empty environment; that process is no sandbox either. `python -m charter.suite.surface` imports the
  package to write the snapshot.
- **`tests/charter_fixtures.py`** is executed: it is the claimant's code. It may define fixtures a suite asks
  for by name only, so that no hook, autouse fixture or replacement of a pytest fixture of the claimant's can
  drop, rewrite or weaken a failing test; that check reads the module's names and is not a sandbox. A
  plugin registered while tests run fails the run.
- **`sys.path`:** `python -m` puts the working directory first, ahead of every installed package. The runner
  takes it off before importing any claimant or definer code and appends the project root instead, so a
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

- The library never reads, logs or stores credentials on its own: callers pass them in.
- CI scans every commit with gitleaks, and secrets in history fail the build.

<!-- guidance: list each secret, what it grants, and how to rotate it. -->

## Hardening

- **Supply chain:** dependencies are pinned in the lock file and updated weekly by Dependabot. GitHub Actions are pinned to commit SHAs.
- **Dependency auto-merge:** Dependabot patch updates get auto-merge queued by `dependabot-automerge.yml`: they still need a code owner's approval, then merge once CI passes.

<!-- guidance: input validation, authentication and authorisation, rate limiting: what this project does and where. -->

## Reporting a vulnerability

Report privately through [GitHub security advisories](https://github.com/andronics/charter/security/advisories/new), never in a public issue.
