# charter

The rules every shared module meets, and the tests that prove a module conforms

charter is for anyone who writes or maintains a shared module. It states what every module must meet (the
[module charter](https://github.com/andronics/charter/blob/main/docs/design/0001-module-charter.md), ten obligations on a module's boundaries) and
ships the Python kit that tests a module against it. A module claims the charter in its `pyproject.toml`,
and one command says whether the suite passes:

```console
$ uv run python -m charter
...
============================== 14 passed in 0.11s ==============================
charter: charter-v1: every test passed
```

The count and the time vary. [Quick Start](Quick-Start) takes a module from nothing to that line.

## Table of Contents

**Getting started**: [Introduction](Introduction) · [Quick Start](Quick-Start)

**Using it**: [API Reference](API-Reference)

**Changing the charter**: [Amending the Charter](Amending-the-Charter)

**Help**: [Troubleshooting](Troubleshooting) · [FAQ](Frequently-Asked-Questions) · [Security](Security)

**Developers**: [Contributing](Contributing) · [Architecture Internals](Architecture-Internals) · [Testing Guide](Testing-Guide) · [Release Process](Release-Process)
