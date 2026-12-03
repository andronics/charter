"""Clause 2: the surface is exactly `__all__`, and matches the committed snapshot (record 0001).

The snapshot, `charter-surface.json` at the project root, is required: `python -m
charter.suite.surface` writes it. Read from source, never run, so these are not seen: what a
function or class defined outside the package's source takes, a non-function's value or type
parameters (`type X = ...` is only a TypeAliasType), a nested class, methods a class inherits, and
the signature a decorator without `functools.wraps` hides. That a `Protocol` appears only where a
caller supplies or swaps, and behaviour, are left to review.
"""

from collections.abc import Sequence
from pathlib import Path
from types import ModuleType

from charter._discovery import Project
from charter.suite._source import Finding, SourceFile, project_sources
from charter.suite.surface import (
    COMMAND,
    SNAPSHOT,
    Exports,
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


def test_all_lists_unique_names_that_resolve(project: Project, subject: ModuleType) -> None:
    findings = check_exports(exports(subject, project.package, project_sources(project)))
    assert not findings, "\n".join(map(str, findings))


def test_the_surface_matches_the_snapshot(
    project_root: Path, project: Project, subject: ModuleType
) -> None:
    sources = project_sources(project)
    findings = check_snapshot(project_root, exports(subject, project.package, sources), sources)
    assert not findings, "\n".join([*map(str, findings), _ADVICE])
