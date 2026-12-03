"""Clause 7: importing does nothing, and nothing is released in `__del__` or an exit hook.

Source half: setup functions are not exempt. Read, never run, so these are not seen:
`weakref.finalize`, a signal handler, and a name given as a string anywhere but `setattr`'s literal.

Import half: every module but `__main__` is imported, in order, by a new Python process with an
empty environment, the suite's `sys.path` and an empty bytecode cache (`charter._probe`, the probe
that gates every import in the runner's process). It must write exactly its own report to stdout and
nothing to stderr, exit 0, and report no exception, warning from the package's own files, thread
started (an audit hook sees it, joined or not), change to the root logger's handlers, level, filters
or `disabled`, or replaced `sys.stdout` or `sys.stderr`. A module that imports a standard library
module this platform lacks (`ModuleNotFoundError` naming one, such as `msvcrt`) is for another
platform, and passes. Not seen: a process started, a file or socket opened, a thread started
from C without `_thread`, other loggers' configuration, warning filters changed.
"""

import ast
from collections.abc import Iterator, Sequence
from pathlib import Path

from charter._discovery import Project
from charter._probe import excerpt, probe
from charter.suite._source import Finding, SourceFile, project_sources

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
    done = probe(root, project)
    findings: list[Finding] = []
    if done.failure is not None:
        return [Finding(init, 1, 7, f"no new Python process to import in: {done.failure}")]
    if done.code is None:
        # The report was written before exit waited on the thread: it names the module.
        why = f"importing every module did not end within {done.timeout:g} s"
        why += ": a thread left running?"
        findings.append(Finding(init, 1, 7, why))
    if done.report is None:
        if done.code is not None:
            why = f"importing every module ended before its report, exit code {done.code}"
            findings.append(Finding(init, 1, 7, f"{why}: sys.exit, os._exit or a crash on import"))
    else:
        if done.problems is None:
            why = f"the import's report can't be read: {excerpt(done.report)}"
            findings.append(Finding(init, 1, 7, why))
        for module, problem in done.problems or []:
            findings.append(Finding(paths.get(module, init), 1, 7, f"importing {module} {problem}"))
        if done.code:
            findings.append(Finding(init, 1, 7, f"the import exited {done.code}"))
    if done.out:
        findings.append(Finding(init, 1, 7, f"importing wrote to stdout: {excerpt(done.out)}"))
    if done.err:
        findings.append(Finding(init, 1, 7, f"importing wrote to stderr: {excerpt(done.err)}"))
    return findings


def test_importing_every_module_does_nothing(project_root: Path, project: Project) -> None:
    findings = check_import(project_root, project, project_sources(project))
    assert not findings, "\n".join(map(str, findings))


def test_nothing_is_released_in_del_or_an_exit_hook(project: Project) -> None:
    findings = check_lifecycle(project_sources(project))
    assert not findings, "\n".join(map(str, findings))
