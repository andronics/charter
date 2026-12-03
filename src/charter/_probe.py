"""The import gate: code the runner imports is imported by a new Python process first.

Nothing of the claimant's is imported in the runner's own process until `_import_probe.py` has
imported every module (but `__main__` and the suites it publishes) and written its report. A module
that ends its process (`os._exit`), or whose import never ends, would otherwise end the run with no
verdict, exit 0 included, or hang it for good. One probe serves the run: the `subject` fixture,
clause 6 and clause 7 read the same result. A suite's parent packages and the claimant's fixtures
module go through the same gate (`probe_entries`) before the runner imports them.
"""

import json
import os
import secrets
import subprocess
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from importlib.util import find_spec
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # _discovery gates a suite's parents through this module
    from charter._discovery import Project

# Run by its path, never imported: the kit doesn't import its own suite. It sits in the suite, which
# the charter's clauses don't bind, because it reads the root logger to compare it.
_SCRIPT = Path(__file__).with_name("suite") / "_import_probe.py"
MARKER = "charter-import-probe "
# Long enough for a slow CI runner to import a large package; a thread that never ends at exit
# hits it.
TIMEOUT = 60.0

# A module's name, or a file to import from its path under a name.
type Entry = str | tuple[str, Path]
type _Key = tuple[object, ...]
_PROBES: dict[_Key, "Probe"] = {}


@dataclass(frozen=True)
class Probe:
    """What the new process did. `problems` is None when it gave no readable report."""

    modules: dict[str, Path]
    problems: list[tuple[str, str]] | None
    report: str | None  # the report as written; None when there was none
    out: str  # stdout without the report
    err: str
    code: int | None  # None: it did not end within TIMEOUT
    timeout: float
    failure: str | None = None  # why no process started
    last: str | None = None  # the module it was importing when it ended, without a report

    def ended(self) -> str:
        """How a process that gave no report ended, naming the module it was importing."""
        where = f", while importing {self.last}" if self.last else ""
        if self.code is None:
            return f"importing every module did not end within {self.timeout:g} s{where}"
        return (
            f"importing every module ended before its report, exit code {self.code}{where}: "
            "sys.exit, os._exit or a crash on import"
        )

    def refusal(self) -> str | None:
        """Why nothing of the claimant's may be imported in this process; None when it may."""
        if self.failure is not None:
            return f"no new Python process to import in: {self.failure}"
        if self.report is None:
            return self.ended()
        if self.problems is None:
            return f"the import's report can't be read: {excerpt(self.report)}"
        return None


# Modules of the standard library that only some platforms build, whatever their configuration.
# An optional one that a build may leave out (`_tkinter`, `_sqlite3`, `readline`) is not here. The
# script keeps its own copy, as it imports nothing of the kit's; a test keeps the two equal.
PLATFORM_ONLY = frozenset(
    {
        *("msvcrt", "winreg", "winsound", "_winapi", "_overlapped", "nt", "_wmi"),
        *("posix", "pwd", "grp", "fcntl", "termios", "resource", "syslog"),
        *("_posixsubprocess", "_posixshmem", "_scproxy"),
    }
)


def not_for_this_platform(error: BaseException) -> bool:
    """Whether `error` is a module only another platform has, such as `msvcrt` on Linux.

    A module that imports one is written for another platform: there is nothing here to check.
    """
    name = getattr(error, "name", None) if type(error) is ModuleNotFoundError else None
    return type(name) is str and name in PLATFORM_ONLY


def probe(root: Path, project: "Project") -> Probe:
    """Import every module of `project` in a new, clean process, once per run."""
    key = (
        str(root),
        project.package,
        project.suite_packages,
        tuple(sys.path),
        sys.executable,
        TIMEOUT,
    )
    if key not in _PROBES:
        modules = project_modules(project)
        _PROBES[key] = _run(root, list(modules), modules)
    return _PROBES[key]


def probe_entries(root: Path, entries: Sequence[Entry]) -> Probe:
    """Import `entries` in order in a new, clean process, once per run."""
    shown = tuple(e if isinstance(e, str) else (e[0], str(e[1])) for e in entries)
    key = ("entries", str(root), shown, tuple(sys.path), sys.executable, TIMEOUT)
    if key not in _PROBES:
        _PROBES[key] = _run(root, entries, {})
    return _PROBES[key]


def project_modules(project: "Project") -> dict[str, Path]:
    """Each module the package's source gives, but `__main__` and its own suites, in order."""
    spec = find_spec(project.package)  # found, not imported
    if spec is None or spec.origin is None:
        return {project.package: Path(project.package)}
    try:
        found = module_files(Path(spec.origin).parent, project.package, project.suite_packages)
    except OSError:  # the source model reports it; the package alone is imported here
        found = []
    # __main__ runs the program.
    modules = {name: path for name, path in found if "__main__" not in name.split(".")}
    return modules or {project.package: Path(spec.origin)}


def module_files(
    package_dir: Path, package: str, exclude: Iterable[str] = ()
) -> list[tuple[str, Path]]:
    """Each `.py` file under `package_dir` and the module it is, in order, less `exclude`'s suites.

    Not `pkgutil`, which misses a directory without `__init__.py`. `__main__.py` is in, directory
    symlinks are followed and each real directory is read once. An unreadable one raises OSError.
    The source model and the probe both list modules with it.
    """
    prefix = f"{package}."
    excluded = [
        package_dir.joinpath(*name.removeprefix(prefix).split("."))
        if name != package
        else package_dir
        for name in exclude
        if name == package or name.startswith(prefix)
    ]
    paths = sorted(_python_files(package_dir), key=lambda p: p.relative_to(package_dir).parts)
    found = []
    for path in paths:
        if any(path.is_relative_to(directory) for directory in excluded):
            continue
        parts = path.relative_to(package_dir).with_suffix("").parts
        if parts[-1] == "__init__":
            parts = parts[:-1]
        found.append((".".join((package, *parts)), path))
    return found


def _python_files(package_dir: Path) -> list[Path]:
    files: list[Path] = []
    seen: set[Path] = set()
    pending = [package_dir]
    while pending:
        directory = pending.pop()
        real = directory.resolve()
        if real in seen:
            continue
        seen.add(real)
        entries = list(os.scandir(directory))  # its OSError names the directory
        for entry in entries:
            path = directory / entry.name
            if entry.is_dir():  # follows symlinks
                pending.append(path)
            elif entry.name.endswith(".py") and entry.is_file():
                files.append(path)
    return files


def _run(root: Path, entries: Sequence[Entry], modules: dict[str, Path]) -> Probe:
    """`modules` are the claimant's, by name: a warning counts only from their files."""
    # A token the module can't guess, so its own output is never taken for the report.
    marker = f"{MARKER}{secrets.token_hex(8)}: "
    path = [os.path.abspath(entry) for entry in sys.path]
    # On stdin, read whole before any module is imported: argv is the module's to read.
    payload = {
        "path": path,
        "modules": [e if isinstance(e, str) else [e[0], str(e[1])] for e in entries],
        "files": [[name, str(each)] for name, each in modules.items()],
        "marker": marker,
    }
    try:
        done = subprocess.run(  # noqa: S603 - this Python, the kit's own script
            [sys.executable, "-I", "-B", str(_SCRIPT)],
            input=json.dumps(payload).encode(),
            env={},
            cwd=root,
            capture_output=True,
            timeout=TIMEOUT,
            check=False,
        )
        stdout, stderr, code = done.stdout, done.stderr, done.returncode
    except subprocess.TimeoutExpired as expired:
        stdout, stderr, code = expired.stdout or b"", expired.stderr or b"", None
    except OSError as error:
        return Probe(modules, None, None, "", "", None, TIMEOUT, failure=str(error))
    out = stdout.decode("utf-8", "replace")
    err = stderr.decode("utf-8", "replace")
    last: str | None = None
    report: str | None = None
    # Its lines, anywhere: a module's output without a newline would come first.
    while (start := out.find(marker)) >= 0:
        end = out.find("\n", start)
        end = len(out) if end < 0 else end + 1
        line = out[start + len(marker) : end]
        out = out[:start] + out[end:]
        if line.startswith("@"):  # the module it is about to import
            announced = _announced(line[1:])
            last = announced if announced is not None else last
        else:
            report = line
            break
    if report is None:
        return Probe(modules, None, None, out, err, code, TIMEOUT, last=last)
    return Probe(modules, problems(report), report, out, err, code, TIMEOUT)


def _announced(text: str) -> str | None:
    try:
        name = json.loads(text)
    except (ValueError, RecursionError):
        return None
    return name if isinstance(name, str) else None


def problems(report: str) -> list[tuple[str, str]] | None:
    """The report's `[module, problem]` pairs, or None if it isn't one."""
    try:
        found = json.loads(report)
    except (ValueError, RecursionError):
        return None
    if not isinstance(found, list) or not all(
        isinstance(p, list) and len(p) == 2 and all(isinstance(s, str) for s in p) for p in found
    ):
        return None
    return [(module, problem) for module, problem in found]


_EXCERPT = 200


def excerpt(text: str) -> str:
    return repr(text[:_EXCERPT]) + (" ..." if len(text) > _EXCERPT else "")
