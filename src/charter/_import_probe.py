"""The import probe's script: import each module in a new process, and say what it did.

`charter._probe` runs it. Its stdin is JSON, read whole before any module is imported, which then
finds it empty: `path`, the parent's sys.path, `modules`, the names to import in order, `files`, the
real paths of the claimant's source, which alone a warning is counted from, `pycache`, an empty
directory that compiled code is looked for in, so that a warning given only while compiling is
seen whatever the bytecode cache holds, and `marker`, MARKER and a token the parent chose. It
imports only the standard library before them. Its one line on stdout is the marker and a JSON list
of `[module, problem]` pairs; anything else on stdout or stderr was written by the modules
imported, or by an exit hook they left.
"""

import importlib
import json
import logging
import os
import sys
import warnings
from typing import Any

MARKER = "charter-import-probe "
# A thread started through threading or _thread, on every Python the kit supports.
_THREAD_EVENTS = frozenset({"_thread.start_new_thread", "_thread.start_joinable_thread"})


def not_for_this_platform(error: BaseException) -> bool:
    """Whether `error` is a standard library module this platform lacks, such as `msvcrt`.

    A module that imports one is written for another platform: there is nothing here to check.
    """
    name = getattr(error, "name", None) if type(error) is ModuleNotFoundError else None
    return type(name) is str and name in sys.stdlib_module_names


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


def main() -> None:
    payload = json.loads(sys.stdin.buffer.read())
    sys.path[:] = payload["path"]
    files = frozenset(payload["files"])
    started: list[str] = []

    def hook(event: str, _arguments: tuple[Any, ...]) -> None:
        if event in _THREAD_EVENTS:
            started.append(event)

    sys.addaudithook(hook)
    # Read on every import, so the script's own modules, imported above, keep their cache.
    sys.pycache_prefix = payload["pycache"]
    streams = (sys.stdout, sys.stderr)
    problems: list[tuple[str, str]] = []
    for module in payload["modules"]:
        logger = _root_logger()
        threads = len(started)
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            try:
                importlib.import_module(module)
            except BaseException as error:  # SystemExit and KeyboardInterrupt are findings here
                if not not_for_this_platform(error):
                    problems.append((module, f"raised {_describe(error)}"))
        problems += [
            (module, f"warned {w.category.__name__} at {w.filename}:{w.lineno}")
            for w in caught
            # A dependency's own warning is its author's to fix, not the claimant's.
            if os.path.realpath(w.filename) in files
        ]
        if len(started) > threads:
            problems.append((module, f"started a thread ({started[threads]})"))
        if not _same(logger, _root_logger()):
            what = "changed the root logger: its handlers, level, filters or disabled"
            problems.append((module, what))
        if sys.stdout is not streams[0] or sys.stderr is not streams[1]:
            problems.append((module, "replaced sys.stdout or sys.stderr"))
            streams = (sys.stdout, sys.stderr)
    line = (payload["marker"] + json.dumps(problems) + "\n").encode()
    # Not print: sys.stdout may be the claimant's now, and what it buffered is flushed at exit.
    while line:
        line = line[os.write(1, line) :]


if __name__ == "__main__":
    main()
