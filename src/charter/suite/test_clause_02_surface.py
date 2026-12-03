"""Clause 2: the surface is `__all__`, fully typed, and matches the snapshot (record 0001).

The snapshot, `charter-surface.json` at the project root, is required: `python -m
charter.suite.surface` writes it. Read from source, never run, so these are not seen: what a
function or class defined outside the package's source takes, a non-function's value or type
parameters (`type X = ...` is only a TypeAliasType), a nested class, methods a class inherits, and
the signature a decorator without `functools.wraps` hides. Fully typed means every parameter and
return of each exported function and public or dunder method is annotated, `self`, `cls` and
`__init__`'s return excepted; where there are `@overload`s, theirs. A class body's `go = impl` is
checked where `impl` is a def there or at the top of its module. Not seen: a method assigned any
other way, what a submodule in `__all__` holds, an exported lambda, an unannotated attribute. That a
`Protocol` appears only where a caller supplies or swaps, public submodules outside `__all__`, and
behaviour, are left to review.
"""

import ast
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType

from charter._discovery import Project
from charter.suite._source import Finding, FunctionNode, SourceFile, project_sources
from charter.suite.surface import (
    COMMAND,
    SNAPSHOT,
    Definition,
    Exports,
    definitions,
    differences,
    exports,
    read_snapshot,
    surface,
)

_ADVICE = (
    f"If the change is meant, run `{COMMAND}` and commit {SNAPSHOT}: removing or changing a name"
    " is breaking (clause 3)."
)


def check_exports(found: Exports) -> list[Finding]:
    """`__all__` exists, holds unique strings, and each names something the package has."""
    return list(found.problems)


def check_snapshot(root: Path, found: Exports, sources: Sequence[SourceFile]) -> list[Finding]:
    """The surface of the names that resolve, against the committed snapshot."""
    entries, problems = surface(found, sources)
    snapshot, missing = read_snapshot(root)
    if missing is not None:
        return [*problems, missing]
    path = root / SNAPSHOT
    return [*problems, *(Finding(path, 1, 2, line) for line in differences(snapshot, entries))]


def check_annotations(found: Exports, sources: Sequence[SourceFile]) -> list[Finding]:
    """Every parameter and return an exported function or public method leaves unannotated."""
    findings = []
    for name, obj in found.objects.items():
        try:
            defined = definitions(obj, sources)
        except KeyboardInterrupt:
            raise
        except BaseException:  # noqa: S112 - the snapshot test reads it too, and reports it
            continue
        for each in defined:
            for node in each.nodes:
                missing = _unannotated(each, node)
                if missing:
                    message = f"`{name}{each.name}`: no annotation on {', '.join(missing)}"
                    findings.append(Finding(each.source.path, node.lineno, 2, message))
    return findings


def _unannotated(definition: Definition, node: FunctionNode) -> list[str]:
    args = node.args
    positional = [*args.posonlyargs, *args.args]
    static = any(
        definition.source.qualified_names(d) & {"staticmethod", "builtins.staticmethod"}
        for d in node.decorator_list
    )
    if definition.method and not static:
        positional = positional[1:]  # self or cls
    parameters: list[tuple[str, ast.arg | None]] = [("", a) for a in positional]
    parameters += [("*", args.vararg), *(("", a) for a in args.kwonlyargs), ("**", args.kwarg)]
    missing = [f"{star}{a.arg}" for star, a in parameters if a is not None and not a.annotation]
    if node.returns is None and not (definition.method and node.name == "__init__"):
        missing.append("the return")
    return missing


def test_all_lists_unique_names_that_resolve(project: Project, subject: ModuleType) -> None:
    findings = check_exports(exports(subject, project.package, project_sources(project)))
    assert not findings, "\n".join(map(str, findings))


def test_the_surface_is_fully_typed(project: Project, subject: ModuleType) -> None:
    sources = project_sources(project)
    findings = check_annotations(exports(subject, project.package, sources), sources)
    assert not findings, "\n".join(map(str, findings))


def test_the_surface_matches_the_snapshot(
    project_root: Path, project: Project, subject: ModuleType
) -> None:
    sources = project_sources(project)
    findings = check_snapshot(project_root, exports(subject, project.package, sources), sources)
    assert not findings, "\n".join([*map(str, findings), _ADVICE])
