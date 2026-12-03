"""The import gate: every module of the claimant is imported by a new Python process first.

Nothing of the claimant's is imported in the runner's own process until `_import_probe.py` has
imported every module (but `__main__` and the suites it publishes) and written its report. A module
that ends its process (`os._exit`), or whose import never ends, would otherwise end the run with no
verdict, exit 0 included, or hang it for good. One probe serves the run: the `subject` fixture,
clause 6 and clause 7 read the same result.
"""

import json
import os
import secrets
import subprocess
import sys
import tempfile
from collections.abc import Iterable
from dataclasses import dataclass
from importlib.util import find_spec
from pathlib import Path

from charter._discovery import Project
from charter._import_probe import MARKER

_SCRIPT = Path(__file__).with_name("_import_probe.py")
# Long enough for a slow CI runner to import a large package; a thread that never ends at exit
# hits it.
TIMEOUT = 60.0

type _Key = tuple[str, str, tuple[str, ...], tuple[str, ...], str, float]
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

    def refusal(self) -> str | None:
        """Why nothing of the claimant's may be imported in this process; None when it may."""
        if self.failure is not None:
            return f"no new Python process to import in: {self.failure}"
        if self.report is None:
            if self.code is None:
                return f"importing every module did not end within {self.timeout:g} s"
            return (
                f"importing every module ended before its report, exit code {self.code}: "
                "sys.exit, os._exit or a crash on import"
            )
        if self.problems is None:
            return f"the import's report can't be read: {excerpt(self.report)}"
        return None


def probe(root: Path, project: Project) -> Probe:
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
        _PROBES[key] = _run(root, project_modules(project))
    return _PROBES[key]


def project_modules(project: Project) -> dict[str, Path]:
    """Each module the package's source gives, but `__main__` and its own suites, in order."""
    spec = find_spec(project.package)  # found, not imported
    if spec is None or spec.origin is None:
        return {project.package: Path(project.package)}
    directory = Path(spec.origin).parent
    excluded = [
        directory.joinpath(*name.split(".")[1:])
        for name in project.suite_packages
        if name.split(".")[0] == project.package
    ]
    modules: dict[str, Path] = {}
    for path in sorted(_python_files(directory), key=lambda p: p.relative_to(directory).parts):
        if any(path.is_relative_to(each) for each in excluded):
            continue
        parts = path.relative_to(directory).with_suffix("").parts
        if parts[-1] == "__init__":
            parts = parts[:-1]
        if "__main__" not in parts:  # it runs the program
            modules[".".join((project.package, *parts))] = path
    return modules or {project.package: Path(spec.origin)}


def _python_files(directory: Path) -> Iterable[Path]:
    """Every `.py` file, through directory symlinks, each real directory once."""
    seen: set[str] = set()
    for here, directories, names in os.walk(directory, followlinks=True):
        real = os.path.realpath(here)
        if real in seen:
            directories.clear()
            continue
        seen.add(real)
        for name in names:
            path = Path(here, name)
            if name.endswith(".py") and path.is_file():
                yield path


def _run(root: Path, modules: dict[str, Path]) -> Probe:
    # A token the module can't guess, so its own output is never taken for the report.
    marker = f"{MARKER}{secrets.token_hex(8)}: "
    path = [os.path.abspath(entry) for entry in sys.path]
    files = sorted({os.path.realpath(each) for each in modules.values()})
    with tempfile.TemporaryDirectory(prefix="charter-pycache-") as pycache:
        # On stdin, read whole before any module is imported: argv is the module's to read.
        payload = {
            "path": path,
            "modules": list(modules),
            "files": files,
            "pycache": pycache,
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
    # Anywhere, not at a line's start: a module's output without a newline would come first.
    start = out.find(marker)
    if start < 0:
        return Probe(modules, None, None, out, err, code, TIMEOUT)
    end = out.find("\n", start)
    end = len(out) if end < 0 else end + 1
    report = out[start + len(marker) : end]
    rest = out[:start] + out[end:]
    return Probe(modules, problems(report), report, rest, err, code, TIMEOUT)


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
