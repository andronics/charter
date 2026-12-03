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
  `subject` fixture imports it when a suite asks.
- **`tests/charter_fixtures.py`** is executed: it is the claimant's code. It may define fixtures a suite asks
  for by name only, so that no hook, autouse fixture or replacement of a pytest fixture of the claimant's can
  drop, rewrite or weaken a failing test; that check reads the module's names and is not a sandbox. The
  project root is appended to `sys.path` for the run, so a module there can be imported, but an installed
  package of the same name still wins.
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
