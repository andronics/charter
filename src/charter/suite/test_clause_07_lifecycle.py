"""Clause 7: importing does nothing, and nothing is released in `__del__` or an exit hook.

Source half: setup functions are not exempt. Read, never run, so these are not seen:
`weakref.finalize`, a signal handler, and a name given as a string anywhere but `setattr`'s literal.

Import half: every module but `__main__` is imported, in order, by a new Python process with an
empty environment and the suite's `sys.path`. It must write exactly its own report to stdout and
nothing to stderr, exit 0, and report no exception, warning, thread started (an audit hook sees it,
joined or not), change to the root logger's handlers, level, filters or `disabled`, or replaced
`sys.stdout` or `sys.stderr`. Not seen: a process started, a file or socket opened, a thread started
from C without `_thread`, other loggers' configuration, warning filters changed.
"""

import ast
import json
import os
import secrets
import subprocess
import sys
from collections.abc import Iterator, Sequence
from pathlib import Path

from charter._discovery import Project
from charter.suite._import_probe import MARKER
from charter.suite._source import Finding, SourceFile, project_sources

_PROBE = Path(__file__).with_name("_import_probe.py")
# Long enough for a slow CI runner to import a large package; a thread that never ends at exit
# hits it.
TIMEOUT = 60.0
_EXCERPT = 200

_FINALIZER = "__del__"
_SETATTR = frozenset({"setattr", "builtins.setattr"})
_ADVICE = "release in an explicit stop or a context manager"


def check_lifecycle(sources: Sequence[SourceFile]) -> list[Finding]:
    """Every `__del__`, however it is bound, and every import of `atexit`."""
    findings: set[tuple[int, int, str]] = set()
    for index, source in enumerate(sources):
        for node in ast.walk(source.tree):
            line = getattr(node, "lineno", 1)
            if _names_finalizer(source, node):
                findings.add((index, line, f"`{_FINALIZER}`: {_ADVICE}"))
            if _imports_atexit(source, node):
                findings.add((index, line, f"imports atexit: {_ADVICE}"))
    return [
        Finding(sources[index].path, line, 7, message) for index, line, message in sorted(findings)
    ]


def _identifiers(node: ast.AST) -> Iterator[str]:
    """Every name `node` spells as code. A string literal is not one."""
    if isinstance(node, ast.Constant):
        return
    for _, value in ast.iter_fields(node):
        for item in value if isinstance(value, list) else [value]:
            if isinstance(item, str):
                yield item


def _names_finalizer(source: SourceFile, node: ast.AST) -> bool:
    if _FINALIZER in _identifiers(node):
        return True
    # setattr is the one way to bind it that spells the name as a string.
    return _FINALIZER in source.string_arguments(node, _SETATTR, 1)


def _imports_atexit(source: SourceFile, node: ast.AST) -> bool:
    # TYPE_CHECKING blocks count: only clause 8 exempts them. A relative import resolves to the
    # package's own name, so it never starts with atexit.
    return any(name.split(".")[0] == "atexit" for name in source.imported(node))


def check_import(root: Path, project: Project, sources: Sequence[SourceFile]) -> list[Finding]:
    """Import every module but `__main__` in a new, clean process, and report what it did."""
    paths = {source.module: source.path for source in sources}
    init = paths.get(project.package, sources[0].path)
    modules = [name for name in paths if name.split(".")[-1] != "__main__"]
    # A token the module can't guess, so its own output is never taken for the report.
    marker = f"{MARKER}{secrets.token_hex(8)}: "
    path = [os.path.abspath(entry) for entry in sys.path]
    # On stdin, read whole before any module is imported: argv is the module's to read.
    payload = json.dumps({"path": path, "modules": modules, "marker": marker}).encode()
    findings: list[Finding] = []
    try:
        done = subprocess.run(  # noqa: S603 - this Python, the kit's own script
            [sys.executable, "-I", "-B", str(_PROBE)],
            input=payload,
            env={},
            cwd=root,
            capture_output=True,
            timeout=TIMEOUT,
            check=False,
        )
        stdout, stderr, code = done.stdout, done.stderr, done.returncode
    except subprocess.TimeoutExpired as expired:
        # The report was written before exit waited on the thread: it names the module.
        why = f"importing every module did not end within {TIMEOUT:g} s: a thread left running?"
        findings.append(Finding(init, 1, 7, why))
        stdout, stderr, code = expired.stdout or b"", expired.stderr or b"", None
    except OSError as error:
        return [Finding(init, 1, 7, f"no new Python process to import in: {error}")]
    out = stdout.decode("utf-8", "replace")
    err = stderr.decode("utf-8", "replace")
    # Anywhere, not at a line's start: a module's output without a newline would come first.
    start = out.find(marker)
    if start < 0:
        if code is not None:
            why = f"importing every module ended before its report, exit code {code}"
            findings.append(Finding(init, 1, 7, f"{why}: sys.exit, os._exit or a crash on import"))
    else:
        end = out.find("\n", start)
        end = len(out) if end < 0 else end + 1
        report = out[start + len(marker) : end]
        out = out[:start] + out[end:]
        problems = _problems(report)
        if problems is None:
            why = f"the import's report can't be read: {_excerpt([report])}"
            findings.append(Finding(init, 1, 7, why))
        for module, problem in problems or []:
            findings.append(Finding(paths.get(module, init), 1, 7, f"importing {module} {problem}"))
        if code:
            findings.append(Finding(init, 1, 7, f"the import exited {code}"))
    if out:
        findings.append(Finding(init, 1, 7, f"importing wrote to stdout: {_excerpt([out])}"))
    if err:
        findings.append(Finding(init, 1, 7, f"importing wrote to stderr: {_excerpt([err])}"))
    return findings


def _problems(report: str) -> list[tuple[str, str]] | None:
    """The report's `[module, problem]` pairs, or None if it isn't one."""
    try:
        problems = json.loads(report)
    except (ValueError, RecursionError):
        return None
    if not isinstance(problems, list) or not all(
        isinstance(p, list) and len(p) == 2 and all(isinstance(s, str) for s in p) for p in problems
    ):
        return None
    return [(module, problem) for module, problem in problems]


def _excerpt(parts: list[str]) -> str:
    text = "".join(parts)
    return repr(text[:_EXCERPT]) + (" ..." if len(text) > _EXCERPT else "")


def test_importing_every_module_does_nothing(project_root: Path, project: Project) -> None:
    findings = check_import(project_root, project, project_sources(project))
    assert not findings, "\n".join(map(str, findings))


def test_nothing_is_released_in_del_or_an_exit_hook(project: Project) -> None:
    findings = check_lifecycle(project_sources(project))
    assert not findings, "\n".join(map(str, findings))
