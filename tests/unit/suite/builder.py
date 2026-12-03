"""A claimant that conforms to charter-v1, written under a directory from the literals here.

No violating source is committed as a file: a test patches these literals. The claimant is a
`src/` package, a scope record and a surface snapshot; `site/` holds the hand-written dist-info of
the claimant and of its one dependency, so nothing is built or installed.
"""

import sys
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path

import pytest

PACKAGE = "demo_module"
DEPENDENCY = "demo_dep"

PYPROJECT = "pyproject.toml"
RECORD = "docs/design/0001-scope.md"
INIT = f"src/{PACKAGE}/__init__.py"
CONFIG = f"src/{PACKAGE}/config.py"
ERRORS = f"src/{PACKAGE}/errors.py"
SUITE = f"src/{PACKAGE}/suite/__init__.py"
SNAPSHOT = "charter-surface.json"

FILES: Mapping[str, str] = {
    PYPROJECT: f"""\
[project]
name = "demo-module"
version = "1.0.0"
requires-python = ">=3.13"
dependencies = ["demo-dep>=1"]

[project.entry-points."charter.suites"]
demo-v1 = "{PACKAGE}.suite"

[tool.charter]
contracts = ["charter-v1"]
record = "{RECORD}"
setup = ["{PACKAGE}.config:resolve"]
""",
    RECORD: """\
# 0001: Scope

One reason to change: how a greeting is configured. It owns that and nothing else.
Setup functions: `resolve`. Third-party dependencies: demo-dep, which joins the words.
""",
    # Byte for byte what `python -m charter.suite.surface` writes for this claimant.
    SNAPSHOT: """\
{
  "Config": {
    "attributes": [
      "greeting: str"
    ],
    "def": "@dataclass(frozen=True) class Config",
    "kind": "class",
    "methods": {}
  },
  "DemoError": {
    "attributes": [
      "category: ClassVar[str] = 'failed'"
    ],
    "def": "class DemoError(Exception)",
    "kind": "class",
    "methods": {}
  },
  "InvalidError": {
    "attributes": [
      "category: ClassVar[str] = 'invalid'"
    ],
    "def": "class InvalidError(DemoError)",
    "kind": "class",
    "methods": {}
  },
  "greet": {
    "def": "def greet(config: Config, name: str) -> str",
    "kind": "function"
  },
  "resolve": {
    "def": "def resolve(environ: Mapping[str, str] | None=None) -> Config",
    "kind": "function"
  }
}
""",
    INIT: f'''\
"""A greeting, configured by its caller."""

import logging

from {DEPENDENCY} import join

from {PACKAGE}.config import Config, resolve
from {PACKAGE}.errors import DemoError, InvalidError

__all__ = ["Config", "DemoError", "InvalidError", "greet", "resolve"]

_LOGGER = logging.getLogger(__name__)


def greet(config: Config, name: str) -> str:
    if not name:
        raise InvalidError("greet: no name")
    _LOGGER.debug("greeting")
    return join(config.greeting, name)
''',
    CONFIG: """\
import os
from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class Config:
    greeting: str


def resolve(environ: Mapping[str, str] | None = None) -> Config:
    source = os.environ if environ is None else environ
    return Config(greeting=source.get("DEMO_GREETING", "hello"))
""",
    ERRORS: """\
from typing import ClassVar


class DemoError(Exception):
    category: ClassVar[str] = "failed"


class InvalidError(DemoError):
    category: ClassVar[str] = "invalid"
""",
    # The claimant publishes a suite of its own, which clauses 4 to 8 don't bind.
    SUITE: '"""demo-v1."""\n',
    f"src/{PACKAGE}/suite/test_demo.py": """\
import pytest


def test_demo() -> None:
    assert pytest
""",
    f"site/{PACKAGE}-1.0.0.dist-info/METADATA": """\
Metadata-Version: 2.1
Name: demo-module
Version: 1.0.0
Requires-Dist: demo-dep>=1
""",
    f"site/{PACKAGE}-1.0.0.dist-info/entry_points.txt": f"""\
[charter.suites]
demo-v1 = {PACKAGE}.suite
""",
    f"site/{DEPENDENCY}/__init__.py": """\
def join(greeting: str, name: str) -> str:
    return f"{greeting}, {name}"
""",
    f"site/{DEPENDENCY}-1.0.0.dist-info/METADATA": """\
Metadata-Version: 2.1
Name: demo-dep
Version: 1.0.0
""",
    # What clause 8 maps the distribution to its import name from.
    f"site/{DEPENDENCY}-1.0.0.dist-info/RECORD": f"""\
{DEPENDENCY}/__init__.py,,
{DEPENDENCY}-1.0.0.dist-info/METADATA,,
""",
}

# Files to write over the conforming ones, by path from the root; None leaves one out.
Patch = Mapping[str, str | None]

METADATA = f"site/{PACKAGE}-1.0.0.dist-info/METADATA"


def declaring(*requirements: str) -> dict[str, str | None]:
    """The claimant's metadata with these requirements added to its own."""
    return {METADATA: FILES[METADATA] + "".join(f"Requires-Dist: {r}\n" for r in requirements)}


def installed(
    name: str, *record: str, requires: tuple[str, ...] = (), entry_points: str | None = None
) -> dict[str, str | None]:
    """A distribution's dist-info, with these files in its RECORD and on disk."""
    info = f"site/{name.replace('-', '_')}-1.0.0.dist-info"
    # importlib.metadata drops a recorded file that doesn't exist.
    files: dict[str, str | None] = {
        f"site/{path}": FILES.get(f"site/{path}", "") for path in record
    }
    metadata = f"Metadata-Version: 2.1\nName: {name}\nVersion: 1.0.0\n"
    return {
        **files,
        f"{info}/METADATA": metadata + "".join(f"Requires-Dist: {r}\n" for r in requires),
        f"{info}/RECORD": "".join(f"{path},,\n" for path in record) if record else None,
        f"{info}/entry_points.txt": entry_points,
    }


@contextmanager
def built(root: Path, patch: Patch | None = None) -> Iterator[Path]:
    """Write the claimant under `root` and make it importable, forgetting its modules after."""
    for relative, text in {**FILES, **(patch or {})}.items():
        if text is None:
            continue
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    with pytest.MonkeyPatch.context() as monkeypatch:
        # A .pyc of one build's module must not answer for another's.
        monkeypatch.setattr(sys, "dont_write_bytecode", True)
        monkeypatch.syspath_prepend(str(root / "site"))
        monkeypatch.syspath_prepend(str(root / "src"))
        try:
            yield root
        finally:
            for name in [m for m in sys.modules if m.split(".")[0] in (PACKAGE, DEPENDENCY)]:
                del sys.modules[name]
