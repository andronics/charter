"""Clause 8, import walk: what a module imports (design record 0001).

Allowed are the standard library, the module itself and what its distribution declares; never a kit
or a suite. Not yet handled:

- mapping a distribution to import names that aren't just its own (PyYAML's `yaml`), a namespace
  package, an editable install or one that records no files. While a declared dependency is one of
  these, or isn't installed, no undeclared import is reported: it could be that dependency's.
- cycles: that no declared dependency depends back on the module.
- an import by call of a name that is relative or computed.

`TYPE_CHECKING` blocks are exempt. That the record names each dependency is left to review.
"""

import ast
import re
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from importlib.metadata import PackageNotFoundError, distribution, entry_points
from pathlib import PurePosixPath

from charter._discovery import GROUP, Project
from charter.suite._source import Finding, SourceFile, project_sources

_KIT = "charter"
_STANDARD = sys.stdlib_module_names | {"__main__"}
_REQUIREMENT_NAME = re.compile(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)")
_MODULE_SUFFIXES = frozenset({".py", ".so", ".pyd"})


@dataclass(frozen=True)
class Declared:
    """The import names of a module's declared dependencies, and whether those are all of them."""

    names: frozenset[str] = frozenset()
    complete: bool = True


def import_names(name: str) -> frozenset[str] | None:
    """The top-level names an installed dependency is imported by, or None if that isn't known yet.

    The seam for the full mapping. Today only a distribution that installs exactly one top level,
    under its own normalised name, is known.
    """
    try:
        files = distribution(name).files
    except PackageNotFoundError:
        return None
    expected = _normalised(name)
    tops: set[str] = set()
    for file in files or ():
        path = PurePosixPath(str(file))
        top = path.parts[0]
        if top in ("..", "__pycache__") or top.endswith((".dist-info", ".data")):
            continue
        if path.suffix == ".pth":  # editable: what it installs is somewhere else
            return None
        if len(path.parts) == 1 and path.suffix in _MODULE_SUFFIXES:
            top = top.split(".")[0]
        tops.add(top)
    return frozenset(tops) if tops == {expected} else None


def _normalised(name: str) -> str:
    return re.sub(r"[-_.]+", "_", name.lower())


def declared_dependencies(project: Project) -> Declared:
    """What `Requires-Dist` names, optional extras and other platforms' included."""
    own = _normalised(project.distribution.metadata["Name"])
    names: set[str] = set()
    complete = True
    for requirement in project.distribution.requires or ():
        match = _REQUIREMENT_NAME.match(requirement)
        if match is None or _normalised(match[1]) == own:
            continue
        found = import_names(match[1])
        if found is None:
            complete = False
        else:
            names |= found
    return Declared(frozenset(names), complete)


def installed_suites() -> tuple[str, ...]:
    """The package of every suite any installed distribution offers."""
    return tuple(sorted({point.value.strip() for point in entry_points(group=GROUP)}))


def check_imports(
    sources: Sequence[SourceFile],
    package: str,
    own_suites: Iterable[str],
    suites: Iterable[str],
    declared: Declared,
) -> list[Finding]:
    """Every import, at any depth, of something the module may not depend on."""
    own_suites, suites = tuple(own_suites), tuple(suites)
    findings: list[Finding] = []
    for source in sources:
        found: set[tuple[int, str]] = set()
        for node in ast.walk(source.tree):
            for name in source.imported(node):
                if source.in_type_checking(node):
                    continue
                message = _refused(name, package, own_suites, suites, declared)
                if message:
                    found.add((getattr(node, "lineno", 1), message))
        findings += [Finding(source.path, line, 8, message) for line, message in sorted(found)]
    return findings


def _refused(
    name: str,
    package: str,
    own_suites: tuple[str, ...],
    suites: tuple[str, ...],
    declared: Declared,
) -> str | None:
    top = name.split(".")[0]
    # Its own suite is test code, even for a definer: the module may not need it to run.
    own = _within(name, own_suites)
    if own:
        return f"imports `{own}`, its own suite: only the suite may"
    if top == package:
        return None
    if top == _KIT:
        return f"imports `{top}`: nothing depends at run time on a kit"
    suite = _within(name, suites)
    if suite:
        return f"imports `{suite}`: nothing depends at run time on a suite"
    if top in _STANDARD or top in declared.names or not declared.complete:
        return None
    return f"imports `{top}`: not the standard library or a declared dependency"


def _within(name: str, packages: tuple[str, ...]) -> str | None:
    """The one of `packages` that `name` is, or is inside."""
    return next((p for p in packages if f"{name}.".startswith(f"{p}.")), None)


def check_project(project: Project, sources: Sequence[SourceFile]) -> list[Finding]:
    return check_imports(
        sources,
        project.package,
        project.suite_packages,
        installed_suites(),
        declared_dependencies(project),
    )


def test_every_import_is_allowed(project: Project) -> None:
    findings = check_project(project, project_sources(project))
    assert not findings, "\n".join(map(str, findings))
