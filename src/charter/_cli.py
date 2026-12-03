"""main(): the command line, the isolated pytest call and the exit code (design record 0002)."""

import argparse
import contextlib
import importlib.util
import inspect
import os
import re
import sys
import threading
from collections.abc import Callable, Iterable, Iterator, MutableMapping, Sequence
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
from charter._errors import CharterError, InvalidError, describe
from charter._manifest import Manifest, find_root, read_manifest
from charter._plugin import RESERVED, Resolved, Run
from charter._probe import probe_entries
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


class _UsageError(InvalidError):
    """A flag or argument the command doesn't take: `invalid`, from the command line."""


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
        # The command is charter's setup function (clause 4): what the run reads of the
        # process, it reads here and passes down.
        return _run(Path.cwd(), os.environ)
    except KeyboardInterrupt:
        _report("charter: interrupted", None)
        return INTERRUPTED
    except CharterError as error:
        _report(str(error), error.hint)
        return EXIT_CODES.get(error.category, 1)
    except BaseException as error:
        # Any other escape, a SystemExit(0) included, is the kit's failure, never a pass.
        _report(
            f"charter: unexpected {describe(error)}",
            "report it: https://github.com/andronics/charter/issues",
        )
        return 1


def _run(cwd: Path, environ: MutableMapping[str, str]) -> int:
    if sys.flags.optimize:
        # Every suite checks with assert, so each check would pass unrun.
        raise CharterError(
            "python: assertions are off (-O or PYTHONOPTIMIZE): every assert in a suite would pass",
            hint="unset PYTHONOPTIMIZE and run without -O",
        )
    root = find_root(cwd)
    manifest = read_manifest(root)
    saved = list(sys.path)
    # `python -m` puts the working directory first, ahead of every installed package, so a stray
    # directory there would answer for a suite, the subject or a helper, and the verdict would
    # depend on where the command ran. It goes; the root is appended instead, so that the fixtures
    # module can import a helper beside it while an installed package still wins.
    drop_inserted(sys.path, cwd)
    if str(root) not in sys.path:
        sys.path.append(str(root))
    try:
        return _run_suites(root, manifest, cwd, environ)
    finally:
        sys.path[:] = saved
        sys.modules.pop(_FIXTURES_MODULE, None)


def drop_inserted(path: list[str], cwd: Path) -> None:
    """Take off the working directory where it stands only because the command runs there.

    That is the entry `python -m` or `-c` put first, and any relative entry that is the working
    directory (an empty or `.` PYTHONPATH part). A later absolute entry equal to it was put there
    on purpose, by an editable install's `.pth` or PYTHONPATH, as `src/` is when the command runs
    from it, and stays.
    """
    if path and not sys.flags.safe_path and _same_directory(path[0], cwd):
        del path[0]
    path[:] = [e for e in path if os.path.isabs(e) or not _same_directory(e, cwd)]


def _same_directory(entry: str, directory: Path) -> bool:
    # A relative entry, or the empty one `python -c` adds, is read against `directory`, which is
    # the working directory wherever this is asked.
    return os.path.realpath(os.path.join(directory, entry)) == os.path.realpath(directory)


def _run_suites(
    root: Path, manifest: Manifest, cwd: Path, environ: MutableMapping[str, str]
) -> int:
    suites = find_suites(manifest.contracts, root)
    arguments = pytest_args(suites, root, cwd)
    for (name, path), argument in zip(suites.items(), arguments, strict=False):
        if "::" in argument or "[" in argument:
            raise CharterError(
                f"suite {name}: its directory, {path}, can't be given to pytest: pytest would read"
                " '[' or '::' in it as a test selection",
                hint="install the environment under a path without '[' or '::'",
            )
    # A role-only claimant needn't be an installable package: its project is found only if asked.
    claims_charter = any(_CHARTER_CLAIM.fullmatch(c) for c in manifest.contracts)
    run = Run(root=root, manifest=manifest, project=find_project(root) if claims_charter else None)
    tally = Tally(suites)
    plugins: list[object] = [_plugin, Resolved(run), tally]
    fixtures = _load_fixtures(root)
    if fixtures:
        plugins += [fixtures, _PytestNames(fixtures, run)]
    with without_environment(environ, PYTEST_ENVIRONMENT):
        exit_code = int(pytest.main(arguments, plugins=plugins))
    if tally.interrupted:
        raise KeyboardInterrupt
    if run.refusal is not None:
        raise run.refusal
    reasons = tally.verdict(exit_code)
    for reason in reasons:
        _report(reason, None)
    # After the reasons, so that a missing project doesn't hide the tests that failed.
    if run.error is not None:
        raise run.error
    if reasons:
        return 1
    _say(f"charter: {', '.join(suites)}: every test passed")
    return 0


def pytest_args(suites: dict[str, Path], root: Path, cwd: Path) -> list[str]:
    """The call that reads the kit's configuration and nothing of the claimant's (decision 10).

    It starts with one argument per suite, in order. `cwd` is the process's working directory,
    which pytest resolves relative arguments against.
    """
    return [
        # Directories, never --pyargs (V1, V2). Relative, because pytest reads `::` and `[` in an
        # argument as a test selection: whatever the suite shares with the root isn't seen.
        *(os.path.relpath(path, cwd) for path in suites.values()),
        "-c",
        str(KIT_INI),  # the claimant's [tool.pytest.ini_options] is never read
        "--rootdir",
        # Node ids relative to the claimant. pytest expands $NAME in --rootdir, so it is given
        # relative to the working directory, below the root: only `..` parts, nothing to expand.
        os.path.relpath(root, cwd),
        "--noconftest",  # no conftest.py from anyone (V2, V4, N1)
        # Not for conftests (there are none): it stops pytest listing every directory from / down
        # to each suite, which costs most of a second where /tmp is large.
        "--confcutdir",
        str(root),
        "--disable-plugin-autoload",  # no pytest11 plugin from the claimant's environment
        "-p",
        "no:cacheprovider",  # nothing written to the claimant's tree
    ]


@contextmanager
def without_environment(environ: MutableMapping[str, str], names: Iterable[str]) -> Iterator[None]:
    """Remove `names` from `environ` for the block, then put back exactly what was there."""
    saved = {name: environ.pop(name, None) for name in names}
    try:
        yield
    finally:
        for name, value in saved.items():
            if value is None:
                environ.pop(name, None)
            else:
                environ[name] = value


def _load_fixtures(root: Path) -> ModuleType | None:
    """The claimant's role fixtures, imported from their path: tests/ needn't be a package."""
    path = root / FIXTURES
    if not path.is_file():
        return None
    shown = FIXTURES.as_posix()
    spec = importlib.util.spec_from_file_location(_FIXTURES_MODULE, path)
    if spec is None or spec.loader is None:  # pragma: no cover - a .py file always has a loader
        raise CharterError(f"{shown}: cannot be imported")
    # Run in a new process first: here, an os._exit would end the run with no verdict.
    refusal = probe_entries(root, [(_FIXTURES_MODULE, path)]).refusal()
    if refusal is not None:
        raise CharterError(f"{shown}: isn't imported: {refusal}")
    module = importlib.util.module_from_spec(spec)
    # Registered first, as an import would, so that dataclasses and pickling in it work.
    sys.modules[_FIXTURES_MODULE] = module
    try:
        spec.loader.exec_module(module)
    except KeyboardInterrupt:
        raise
    except BaseException as error:
        # SystemExit(0) would look like a pass, and a pytest skip or exit is a BaseException too.
        raise CharterError(f"{shown}: importing it: {describe(error)}") from error
    _check_fixtures(module, shown)
    # pytest registers a new module holding only the fixtures vetted: the claimant's own could
    # offer a hook through a module __getattr__ and __dir__, or gain one once checked.
    vetted = ModuleType(_FIXTURES_MODULE, module.__doc__)
    for attribute, value in vars(module).items():
        if isinstance(value, FixtureFunctionDefinition):
            setattr(vetted, attribute, value)
    return vetted


def _fixtures_in(module: ModuleType) -> list[FixtureFunctionDefinition]:
    """Every fixture `module` defines: two may share a name, and pytest registers both."""
    return [
        value for value in vars(module).values() if isinstance(value, FixtureFunctionDefinition)
    ]


def _check_fixtures(module: ModuleType, shown: str) -> None:
    """Fixtures a suite asks for, only: a hook or an autouse fixture would act on every test."""
    for fixture in _fixtures_in(module):
        # Private, as the class is: pytest has no public way to read a fixture's autouse.
        if fixture._fixture_function_marker.autouse:
            raise InvalidError(
                f"{shown}: defines {fixture.name!r} with autouse: "
                "a role fixture runs only where asked for",
                hint="drop autouse=True; a suite asks for the fixtures it needs by name",
            )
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


class _PytestNames:
    """Refuses a claimant fixture that replaces one pytest provides, once pytest's are known."""

    def __init__(self, module: ModuleType, run: Run) -> None:
        self.module = module
        self.run = run

    def pytest_sessionstart(self, session: pytest.Session) -> None:
        provided = _provided_by_pytest(session.config, skip=(self.module, _plugin))
        for name in sorted({fixture.name for fixture in _fixtures_in(self.module)}):
            if name in provided:
                self.run.refusal = InvalidError(
                    f"{FIXTURES.as_posix()}: defines {name!r}, a fixture pytest itself provides",
                    hint="rename it: replacing it changes what every suite's tests are given",
                )
                raise pytest.UsageError(str(self.run.refusal))


def _provided_by_pytest(config: pytest.Config, skip: tuple[object, ...]) -> set[str]:
    """The fixtures pytest's own plugins define, read from the plugins registered for this run."""
    # `request` isn't among them: pytest refuses a fixture of that name itself.
    names: set[str] = set()
    for plugin in config.pluginmanager.get_plugins():
        if any(plugin is other for other in skip):
            continue
        # A module or a class defines fixtures in its own namespace, an instance in its class's:
        # pytest 8.4.0 registers legacypath's tmpdir plugin as the class, later ones an instance.
        namespace = vars(plugin) if isinstance(plugin, ModuleType | type) else vars(type(plugin))
        for value in namespace.values():
            fixture = value.__func__ if isinstance(value, staticmethod | classmethod) else value
            if isinstance(fixture, FixtureFunctionDefinition):
                names.add(fixture.name)
    return names


def _report(what_and_why: str, hint: str | None) -> None:
    _say(f"error: {what_and_why}")
    if hint:
        _say(f"hint: {hint}")


def _say(line: str) -> None:
    """One of the kit's lines, on stderr, after whatever stdout already holds."""
    # Piped, as in a CI log, stdout is block-buffered: pytest's summary would come out last.
    try:
        sys.stdout.flush()
    except OSError:
        _discard_stdout()
    except (AttributeError, ValueError):
        pass  # no stdout, or a closed one: nothing is left to flush
    sys.stderr.write(f"{line}\n")


def _discard_stdout() -> None:
    """Point a stdout that can't be flushed at the null device."""
    # What it still holds is flushed again as Python exits, and failing then would replace the
    # exit code with 120.
    with contextlib.suppress(OSError, ValueError):
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, sys.stdout.fileno())
        os.close(devnull)


def leave(command: Callable[[], int]) -> NoReturn:
    """End the process with `command`'s exit code. Anything it lets escape exits 1, never 0.

    The process exits as usual, exit hooks and coverage's data included, unless a thread that isn't
    a daemon is still running: Python would wait for it, so it ends there with os._exit, once its
    output is flushed. Not seen: an exit hook that ends the process itself.
    """
    try:
        code = command()
    except BaseException:  # the last guard: nothing it holds is safe to describe
        code = 1
        with contextlib.suppress(BaseException):
            _say("error: charter: unexpected failure, not described")
    code = code if type(code) is int and 0 <= code <= 255 else 1
    if _threads_left():
        for stream in (sys.stdout, sys.stderr):
            with contextlib.suppress(BaseException):
                stream.flush()
        os._exit(code)
    raise SystemExit(code)


def _threads_left() -> bool:
    """Whether a thread that isn't a daemon is still running: exit would wait for it."""
    try:
        main_thread = threading.main_thread()
        return any(
            t is not main_thread and t.is_alive() and not t.daemon for t in threading.enumerate()
        )
    except BaseException:  # its threads are the claimant's: when in doubt, don't wait
        return True
