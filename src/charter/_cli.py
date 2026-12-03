"""main(): the command line, the isolated pytest call and the exit code (design record 0002)."""

import argparse
import importlib.util
import inspect
import os
import re
import sys
from collections.abc import Iterable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from types import ModuleType
from typing import NoReturn

import pytest

# Public as `pytest.fixture`'s return type only from 8.4 on; read to find a renamed fixture.
from _pytest.fixtures import FixtureFunctionDefinition

import charter
from charter import _plugin
from charter._discovery import find_project, find_suites
from charter._errors import CharterError, InvalidError
from charter._manifest import find_root, read_manifest
from charter._plugin import RESERVED, Resolved, Run
from charter._tally import Tally

KIT_INI = Path(__file__).with_name("pytest.ini")
FIXTURES = Path("tests", "charter_fixtures.py")
# Both still apply under -c (N2): with them, the claimant's environment could filter or add plugins.
PYTEST_ENVIRONMENT = ("PYTEST_ADDOPTS", "PYTEST_PLUGINS")
EXIT_CODES = {"invalid": 3, "not_found": 4, "conflict": 5}
USAGE = 2
INTERRUPTED = 130
_CHARTER_CLAIM = re.compile(r"charter-v[1-9][0-9]*")
# The name the claimant's fixtures module is imported under, for the length of the run.
_FIXTURES_MODULE = "_charter_claimant_fixtures"

_EPILOG = """\
exit codes:
  0    every claimed suite ran and every collected test passed
  1    a test did not pass, or the run failed
  2    an unknown flag or an argument
  3    invalid configuration: [tool.charter], pyproject.toml or tests/charter_fixtures.py
  4    not found: pyproject.toml, a claimed suite or the project's package
  5    two installed distributions offer one suite
  130  interrupted
"""


class _UsageError(Exception):
    pass


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        # Reported by main() in the kit's own `error: <what failed>: <why>` form.
        raise _UsageError(message)


def _parser() -> argparse.ArgumentParser:
    parser = _Parser(
        prog="python -m charter",
        description=(
            "Run every suite the project's [tool.charter] claims, isolated from its pytest "
            "settings. It passes only if every collected test of every claimed suite passed."
        ),
        epilog=_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=f"charter {charter.__version__}")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """The command: the manifest is its only input, so no flag can make it run less."""
    try:
        _parser().parse_args(argv)
    except _UsageError as error:
        _report(f"command line: {error}", "run: python -m charter --help")
        return USAGE
    except SystemExit as done:  # --help or --version, already printed to stdout
        return done.code if isinstance(done.code, int) else 0
    try:
        return _run(Path.cwd())
    except KeyboardInterrupt:
        _report("charter: interrupted", None)
        return INTERRUPTED
    except CharterError as error:
        _report(str(error), error.hint)
        return EXIT_CODES.get(error.category, 1)
    except BaseException as error:
        # Any other escape, a SystemExit(0) included, is the kit's failure, never a pass.
        _report(
            f"charter: unexpected {type(error).__name__}: {error}",
            "report it: https://github.com/andronics/charter/issues",
        )
        return 1


def _run(cwd: Path) -> int:
    root = find_root(cwd)
    manifest = read_manifest(root)
    suites = find_suites(manifest.contracts)
    # A role-only claimant needn't be an installable package: its project is found only if asked.
    claims_charter = any(_CHARTER_CLAIM.fullmatch(c) for c in manifest.contracts)
    run = Run(root=root, manifest=manifest, project=find_project(root) if claims_charter else None)
    tally = Tally(suites)
    try:
        fixtures = _load_fixtures(root)
        plugins = [_plugin, Resolved(run), tally, *([fixtures] if fixtures else [])]
        with without_environment(PYTEST_ENVIRONMENT):
            exit_code = int(pytest.main(pytest_args(suites, root), plugins=plugins))
    finally:
        sys.modules.pop(_FIXTURES_MODULE, None)
    if tally.interrupted:
        raise KeyboardInterrupt
    if run.error is not None:
        raise run.error
    reasons = tally.verdict(exit_code)
    for reason in reasons:
        _report(reason, None)
    if reasons:
        return 1
    sys.stderr.write(f"charter: {', '.join(suites)}: every test passed\n")
    return 0


def pytest_args(suites: dict[str, Path], root: Path) -> list[str]:
    """The call that reads the kit's configuration and nothing of the claimant's (decision 10)."""
    return [
        *(str(path) for path in suites.values()),  # directories, never --pyargs (V1, V2)
        "-c",
        str(KIT_INI),  # the claimant's [tool.pytest.ini_options] is never read
        "--rootdir",
        str(root),  # node ids relative to the claimant
        "--noconftest",  # no conftest.py from anyone (V2, V4, N1)
        "--disable-plugin-autoload",  # no pytest11 plugin from the claimant's environment
        "-p",
        "no:cacheprovider",  # nothing written to the claimant's tree
    ]


@contextmanager
def without_environment(names: Iterable[str]) -> Iterator[None]:
    """Remove `names` from the environment for the block, then put back exactly what was there."""
    saved = {name: os.environ.pop(name, None) for name in names}
    try:
        yield
    finally:
        for name, value in saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def _load_fixtures(root: Path) -> ModuleType | None:
    """The claimant's role fixtures, imported from their path: tests/ needn't be a package."""
    path = root / FIXTURES
    if not path.is_file():
        return None
    shown = FIXTURES.as_posix()
    spec = importlib.util.spec_from_file_location(_FIXTURES_MODULE, path)
    if spec is None or spec.loader is None:  # pragma: no cover - a .py file always has a loader
        raise CharterError(f"{shown}: cannot be imported")
    module = importlib.util.module_from_spec(spec)
    # Registered first, as an import would, so that dataclasses and pickling in it work.
    sys.modules[_FIXTURES_MODULE] = module
    try:
        spec.loader.exec_module(module)
    except KeyboardInterrupt:
        raise
    except BaseException as error:
        # SystemExit(0) would look like a pass, and a pytest skip or exit is a BaseException too.
        raise CharterError(f"{shown}: importing it: {type(error).__name__}: {error}") from error
    _check_fixtures(module, shown)
    return module


def _check_fixtures(module: ModuleType, shown: str) -> None:
    """Fixtures only: a hook could drop failing tests unseen, which would be a waiver."""
    for attribute, value in vars(module).items():
        # pluggy registers a routine named pytest_*, or one marked with @pytest.hookimpl.
        if attribute.startswith("pytest_") or (
            inspect.isroutine(value) and hasattr(value, "pytest_impl")
        ):
            raise InvalidError(
                f"{shown}: defines {attribute!r}: only fixtures are allowed, not hooks or plugins",
                hint="move it out; the kit loads nothing else of the claimant's pytest setup",
            )
        names = {attribute}
        if isinstance(value, FixtureFunctionDefinition):
            names.add(value.name)
        if clash := names & RESERVED:
            raise InvalidError(
                f"{shown}: defines {min(clash)!r}, which is reserved for the kit's fixture",
                hint="rename it; project_root, manifest, project and subject come from the kit",
            )


def _report(what_and_why: str, hint: str | None) -> None:
    sys.stderr.write(f"error: {what_and_why}\n")
    if hint:
        sys.stderr.write(f"hint: {hint}\n")
