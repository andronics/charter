"""Clause 7, source half: nothing is released in `__del__` or an exit hook (design record 0001).

Setup functions are not exempt. Read, never run, so these are not seen: `weakref.finalize`, a
signal handler, and a name given as a string anywhere but `setattr`'s literal.
"""

import ast
from collections.abc import Iterator, Sequence

from charter._discovery import Project
from charter.suite._source import Finding, SourceFile, project_sources

_FINALIZER = "__del__"
_SETATTR = frozenset({"setattr", "builtins.setattr"})
_IMPORTERS = frozenset(
    {"__import__", "builtins.__import__", "importlib.__import__", "importlib.import_module"}
)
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
    return _call_with(source, node, _SETATTR, 1, None, _FINALIZER)


def _imports_atexit(source: SourceFile, node: ast.AST) -> bool:
    # TYPE_CHECKING blocks count: only clause 8 exempts them.
    if isinstance(node, ast.Import):
        return any(alias.name == "atexit" for alias in node.names)
    if isinstance(node, ast.ImportFrom):
        return node.level == 0 and node.module == "atexit"
    return _call_with(source, node, _IMPORTERS, 0, "name", "atexit")


def _call_with(
    source: SourceFile,
    node: ast.AST,
    functions: frozenset[str],
    position: int,
    keyword: str | None,
    literal: str,
) -> bool:
    """Whether `node` calls one of `functions` with `literal` at `position` or as `keyword`."""
    if not isinstance(node, ast.Call) or not source.qualified_names(node.func) & functions:
        return False
    arguments = node.args[position : position + 1]
    arguments += [k.value for k in node.keywords if keyword and k.arg == keyword]
    return any(isinstance(a, ast.Constant) and a.value == literal for a in arguments)


def test_nothing_is_released_in_del_or_an_exit_hook(project: Project) -> None:
    findings = check_lifecycle(project_sources(project))
    assert not findings, "\n".join(map(str, findings))
