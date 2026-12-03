"""The import probe's script: import each module in a new process, and say what it did.

`charter._probe` runs it. Its stdin is JSON, read whole before any module is imported, which then
finds it empty: `path`, the parent's sys.path, `modules`, what to import in order (a name, or a
`[name, path]` pair: a file imported from its path under that name), `files`, `[module, path]`
pairs of the claimant's source, which alone a warning is counted from, and `marker`, a prefix and a
token the parent chose. It imports only the standard library before them.

Each file in `files` is compiled first, so that a warning given only while compiling
(`SyntaxWarning`) is seen whatever the bytecode cache holds; the imports then use the cache as
usual. Before each import it writes the marker, `@` and the module's name as JSON on a line of its
own, so that a crash or a hang names the module; at the end, the marker and a JSON list of
`[module, problem]` pairs. Anything else on stdout or stderr was written by the modules imported,
or by an exit hook they left. A thread that isn't a daemon, still running after the report, is
already a problem reported: the process ends there, as Python would otherwise wait for it.
"""

import importlib
import importlib.util
import json
import logging
import os
import sys
import threading
import warnings
from typing import Any

# A thread started through threading or _thread, on every Python the kit supports.
_THREAD_EVENTS = frozenset({"_thread.start_new_thread", "_thread.start_joinable_thread"})
# Where a warning given with a stacklevel past the module's own frame lands: the import machinery,
# or this script, which runs the import. It is the module's.
_IMPORTERS = frozenset(
    os.path.realpath(path) for path in (importlib.__file__ or "", __file__) if path
)

# Modules of the standard library that only some platforms build, whatever their configuration.
# An optional one that a build may leave out (`_tkinter`, `_sqlite3`, `readline`) is not here.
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
    The same as `charter._probe`'s: this script imports nothing of the kit's.
    """
    name = getattr(error, "name", None) if type(error) is ModuleNotFoundError else None
    return type(name) is str and name in PLATFORM_ONLY


def _describe(error: BaseException) -> str:
    # Its own, not charter._errors': this script imports nothing of the kit's.
    try:
        message = str(error)
    except BaseException:  # its __str__ is the claimant's
        message = "(its message could not be read)"
    return f"{type(error).__name__}: {message}" if message else type(error).__name__


def _root_logger() -> tuple[Any, ...]:
    root = logging.getLogger()
    return (root, *root.handlers, None, root.level, *root.filters, None, root.disabled)


def _same(before: tuple[Any, ...], after: tuple[Any, ...]) -> bool:
    # By identity: a handler's __eq__ is its author's.
    return len(before) == len(after) and all(
        a is b or (type(a) is type(b) and type(a) in (int, bool) and a == b)
        for a, b in zip(before, after, strict=True)
    )


def _write(text: str) -> None:
    # Not print: sys.stdout may be the claimant's now, and what it buffered is flushed at exit.
    line = text.encode()
    while line:
        line = line[os.write(1, line) :]


def _import(entry: str | list[str]) -> None:
    if isinstance(entry, str):
        importlib.import_module(entry)
        return
    name, path = entry
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"{path}: cannot be imported")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # as the runner registers it
    spec.loader.exec_module(module)


def _warned(caught: list[warnings.WarningMessage], files: set[str], compiled: bool) -> list[str]:
    found = []
    for w in caught:
        filename = os.path.realpath(w.filename)
        if not compiled and issubclass(w.category, SyntaxWarning) and filename in files:
            continue  # compiling found it first
        # A dependency's own warning is its author's to fix, not the claimant's.
        machinery = filename in _IMPORTERS or w.filename.startswith("<frozen importlib")
        if filename in files or machinery:
            found.append(f"warned {w.category.__name__} at {w.filename}:{w.lineno}")
    return found


def _compiled(files: list[list[str]], known: set[str]) -> list[tuple[str, str]]:
    """Each file compiled afresh: the warnings only compiling gives."""
    problems = []
    for module, path in files:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            try:
                with open(path, "rb") as source:
                    compile(source.read(), path, "exec", dont_inherit=True)
            except (SyntaxError, ValueError, OSError):
                continue  # the import says so, with the module's name
        problems += [(module, problem) for problem in _warned(caught, known, compiled=True)]
    return problems


def main() -> None:
    payload = json.loads(sys.stdin.buffer.read())
    sys.path[:] = payload["path"]
    files = {os.path.realpath(path) for _, path in payload["files"]}
    started: list[str] = []

    def hook(event: str, _arguments: tuple[Any, ...]) -> None:
        if event in _THREAD_EVENTS:
            started.append(event)

    sys.addaudithook(hook)
    problems = _compiled(payload["files"], files)
    streams = (sys.stdout, sys.stderr)
    for entry in payload["modules"]:
        module = entry if isinstance(entry, str) else entry[0]
        _write(f"{payload['marker']}@{json.dumps(module)}\n")
        logger = _root_logger()
        threads = len(started)
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            try:
                _import(entry)
            except BaseException as error:  # SystemExit and KeyboardInterrupt are findings here
                if not not_for_this_platform(error):
                    problems.append((module, f"raised {_describe(error)}"))
        problems += [(module, problem) for problem in _warned(caught, files, compiled=False)]
        if len(started) > threads:
            problems.append((module, f"started a thread ({started[threads]})"))
        if not _same(logger, _root_logger()):
            what = "changed the root logger: its handlers, level, filters or disabled"
            problems.append((module, what))
        if sys.stdout is not streams[0] or sys.stderr is not streams[1]:
            problems.append((module, "replaced sys.stdout or sys.stderr"))
            streams = (sys.stdout, sys.stderr)
    _write(payload["marker"] + json.dumps(problems) + "\n")
    main_thread = threading.main_thread()
    if any(t is not main_thread and t.is_alive() and not t.daemon for t in threading.enumerate()):
        os._exit(0)  # the thread is reported; exit would wait for it


if __name__ == "__main__":
    main()
