"""Clause 8: what a module imports and what its dependencies depend on (design record 0001).

Allowed are the standard library, the module itself and what its distribution declares in
`Requires-Dist`, every extra included; never a kit or a suite. An import name is mapped to the
installed distributions that provide it by `packages_distributions()`, and by each declared
distribution's files and top-level `.pth` files (an editable install: a directory's importable
packages and modules, less a repository root's helpers such as `tests`, or the names a
setuptools, editables, meson-python or scikit-build-core redirector maps). The module's own
`.pth` gives nothing: the module is its package. A namespace package passes if any of its
providers is declared. Every undeclared import is reported; a name no installed distribution
provides passes only as the normalised name of a declared one that can't be read (not installed,
or naming nothing the suite reads), the one name known without it. A declared requirement without
a marker must be installed.

No declared dependency may depend back on the module, through `Requires-Dist` at any depth, except
through an edge that only an extra nobody on the path requests brings. A distribution that isn't
installed isn't followed. Not seen: an import by call of a name that is relative or computed.
No requirement that an install without extras may bring is on `charter`, nor on another
distribution that publishes a suite unless the module imports something of it: a module that also
defines a role, or an API package, is depended on for its code. Where distributions share a top
level, the full imported name says whose is imported; one whose files list nothing under it (an
editable install) counts as imported. One that isn't installed isn't known to publish a suite.

`TYPE_CHECKING` blocks are exempt. That the record names each dependency is left to review.
"""

import ast
import os
import sys
from collections import deque
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from importlib.metadata import (
    Distribution,
    PackageNotFoundError,
    PackagePath,
    distribution,
    entry_points,
    packages_distributions,
)
from pathlib import Path

from charter._discovery import GROUP, Project
from charter.suite._metadata import (
    Requirement,
    declared_requirements,
    normalised,
    requirements,
)
from charter.suite._source import Finding, SourceFile, project_sources

_KIT = "charter"
# The standard library names another Python the kit supports has and this one may lack, for an
# import gated by `sys.version_info`: 3.14 added these to 3.13's, and dropped `_compression`.
OTHER_PYTHONS = frozenset(
    {
        *("_ast_unparse", "_compression", "_hmac", "_py_warnings", "_remote_debugging"),
        *("_types", "_zstd", "annotationlib", "compression"),
    }
)
_STANDARD = sys.stdlib_module_names | OTHER_PYTHONS | {"__main__"}
_INSTALLER_DIRECTORIES = ("..", "__pycache__")
_INSTALLER_SUFFIXES = (".dist-info", ".data", ".egg-info")
_MODULE_SUFFIXES = frozenset({"py", "pyc", "pyw", "so", "pyd"})
# What marks a directory as a repository root, and the helpers there that aren't the distribution's:
# setuptools' flat-layout exclusions.
_ROOT_MARKERS = ("pyproject.toml", "setup.py", "setup.cfg")
_ROOT_HELPERS = frozenset(
    {
        *("benchmark", "benchmarks", "bin", "build", "changelog", "ci", "conftest", "debian"),
        *("dist", "doc", "docs", "documentation", "env", "example", "examples", "exercise"),
        *("exercises", "fabfile", "htmlcov", "manpages", "news", "newsfragments", "noxfile"),
        *("python", "requirements", "scripts", "setup", "site", "site_scons", "src", "tasks"),
        *("test", "tests", "tools", "unit_test", "unit_tests", "util", "utils", "venv"),
    }
)


@dataclass(frozen=True)
class Dependencies:
    """What a module declares, and which installed distributions provide each import name.

    Distributions are by normalised name. `providers` maps a top-level import name to every
    installed distribution known to provide it; `unread` holds the declared distributions that
    provide no name it knows of, by the name each requirement gives, and `missing` those of them
    that aren't installed.
    """

    declared: frozenset[str] = frozenset()
    providers: Mapping[str, frozenset[str]] = field(default_factory=dict)
    # Normalised name -> the name to show: as installed, or for `unread` as required.
    names: Mapping[str, str] = field(default_factory=dict)
    unread: Mapping[str, str] = field(default_factory=dict)
    missing: frozenset[str] = frozenset()


def top_levels(found: Distribution, editable: bool = True) -> frozenset[str]:
    """The top-level import names a distribution's files give, through a top-level `.pth` too.

    With `editable` false, a `.pth` gives nothing.
    """
    names: set[str] = set()
    for file in found.files or ():
        parts = file.parts
        top = parts[0]
        if top in _INSTALLER_DIRECTORIES or top.endswith(_INSTALLER_SUFFIXES):
            continue
        if len(parts) > 1:
            names.add(top)
        elif file.suffix == ".pth":  # only at the top does site read it: an editable install
            if editable:
                names |= _pth_names(found, file)
        else:
            module = _module_name(top)
            if module:
                names.add(module)
    return frozenset(name for name in names if name.isidentifier())


def _module_name(filename: str) -> str | None:
    """The module a file is, whatever interpreter or platform its tag names.

    Not `inspect.getmodulename`, which knows only the running interpreter's extension tags: a
    `.cpython-313-...so` read on 3.14, or a `.pyd`, would name nothing.
    """
    stem, dot, suffix = filename.rpartition(".")
    if not dot or suffix not in _MODULE_SUFFIXES:
        return None
    return stem.split(".")[0] or None


def _pth_names(found: Distribution, file: PackagePath) -> set[str]:
    """What a `.pth` puts on the path: a directory's entries, or a setuptools finder's MAPPING."""
    path = Path(str(found.locate_file(file)))
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return set()
    names: set[str] = set()
    for line in (raw.strip() for raw in lines):
        if not line or line.startswith("#"):
            continue
        if line.startswith(("import ", "import\t")):
            module = line.split()[1].rstrip(";").split(".")[0]
            names |= _finder_names(path.parent / f"{module}.py")
        else:
            names |= _directory_names(path.parent / line)
    return names


def _directory_names(directory: Path) -> set[str]:
    """The packages and modules importable from a directory a `.pth` adds.

    At a repository root (a flat layout) only regular packages and modules count, less the helpers
    setuptools leaves out of one, so `tests` or `scripts` beside the package isn't provided.
    """
    try:
        entries = list(os.scandir(directory))
    except OSError:
        return set()
    root = any((directory / marker).is_file() for marker in _ROOT_MARKERS)
    names = set()
    for entry in entries:
        if entry.is_dir():
            name: str | None = entry.name
            if root and not (Path(entry.path) / "__init__.py").is_file():
                continue
        else:
            name = _module_name(entry.name)
        if not name or not name.isidentifier():
            continue
        if root and (name in _ROOT_HELPERS or name.startswith("_")):
            continue
        names.add(name)
    return names


def _finder_names(path: Path) -> set[str]:
    """The top levels an editable redirector maps, from the literals its installer writes.

    setuptools: `MAPPING` and `NAMESPACES`. editables: `F.map_module("name", path)`.
    meson-python: `install({"name", ...}, ...)`. scikit-build-core: `install({"name": path},
    {"name": path}, ...)`.
    Any other finder names nothing, and its distribution answers to its own name only.
    """
    try:
        tree = ast.parse(path.read_bytes())
    except (OSError, SyntaxError, ValueError, RecursionError, MemoryError):
        return set()
    names: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        function = (
            node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
        )
        if function == "map_module":
            names |= _strings(node.args[:1])
        elif function == "install":
            for argument in node.args[:2]:
                if isinstance(argument, ast.Set):
                    names |= _strings(argument.elts)
                elif isinstance(argument, ast.Dict):
                    names |= _strings(argument.keys)
    for node in tree.body:
        target, value = (
            (node.targets[0], node.value)
            if isinstance(node, ast.Assign) and len(node.targets) == 1
            else (node.target, node.value)
            if isinstance(node, ast.AnnAssign)
            else (None, None)
        )
        if (
            isinstance(target, ast.Name)
            and target.id in ("MAPPING", "NAMESPACES")
            and isinstance(value, ast.Dict)
        ):
            names |= _strings(value.keys)
    return names


def _strings(nodes: Iterable[ast.expr | None]) -> set[str]:
    """The top level of each string literal among `nodes`."""
    return {
        node.value.split(".")[0]
        for node in nodes
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value
    }


def dependencies(project: Project) -> Dependencies:
    """The module's declared dependencies, and every installed provider of each import name."""
    providers: dict[str, set[str]] = {}
    names: dict[str, str] = {}
    for name, provided_by in packages_distributions().items():
        for each in provided_by:
            if each:  # a distribution with broken metadata has no Name
                providers.setdefault(name, set()).add(normalised(each))
                names.setdefault(normalised(each), each)
    own = project.distribution.metadata["Name"]
    declared = {normalised(own): own}
    declared |= {r.key: r.name for r in declared_requirements(project)}
    missing = set()
    for key, written in declared.items():
        try:
            found = distribution(written)
        except PackageNotFoundError:
            missing.add(key)
            continue
        # Its own editable .pth may add the whole repository: the module is its package alone.
        for name in top_levels(found, editable=key != normalised(own)):
            providers.setdefault(name, set()).add(key)
        names.setdefault(key, found.metadata["Name"] or written)
    provided = {key for each in providers.values() for key in each}
    return Dependencies(
        declared=frozenset(declared),
        providers={name: frozenset(each) for name, each in providers.items()},
        names=names,
        # The module's own package is its own business, provided or not.
        unread={
            key: written
            for key, written in declared.items()
            if key not in provided and key != normalised(own)
        },
        missing=frozenset(missing),
    )


def installed_suites() -> tuple[str, ...]:
    """The package of every suite any installed distribution offers."""
    return tuple(sorted({point.value.strip() for point in entry_points(group=GROUP)}))


def check_imports(
    sources: Sequence[SourceFile],
    package: str,
    own_suites: Iterable[str],
    suites: Iterable[str],
    known: Dependencies,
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
                message = _refused(name, package, own_suites, suites, known)
                if message:
                    found.add((getattr(node, "lineno", 1), message))
        findings += [Finding(source.path, line, 8, message) for line, message in sorted(found)]
    return findings


def _refused(
    name: str,
    package: str,
    own_suites: tuple[str, ...],
    suites: tuple[str, ...],
    known: Dependencies,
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
    if top in _STANDARD:
        return None
    providers = known.providers.get(top, frozenset())
    if providers & known.declared:
        return None
    if providers:
        listed = _listed(known.names.get(key, key) for key in providers)
        return f"imports `{top}`, from {listed}: not the standard library or a declared dependency"
    # Nothing installed provides it: of a declared distribution that can't be read, only the
    # distribution's own name is known, so any other name is reported rather than trusted.
    if normalised(top) in known.unread:
        return None
    message = f"imports `{top}`: no installed distribution provides it"
    absent = [name for key, name in known.unread.items() if key in known.missing]
    opaque = [name for key, name in known.unread.items() if key not in known.missing]
    if absent:
        message += (
            f"; {_listed(absent)} declared but not installed, so only their own names pass:"
            " install them"
        )
    if opaque:
        message += (
            f"; {_listed(opaque)} installed, but naming nothing the suite reads (an editable"
            " finder it doesn't know?), so only their own names pass"
        )
    return message


def _listed(names: Iterable[str]) -> str:
    return ", ".join(f"`{name}`" for name in sorted(set(names)))


def _within(name: str, packages: tuple[str, ...]) -> str | None:
    """The one of `packages` that `name` is, or is inside."""
    return next((p for p in packages if f"{name}.".startswith(f"{p}.")), None)


def check_run_time(
    root: Path, project: Project, sources: Sequence[SourceFile], known: Dependencies
) -> list[Finding]:
    """Every requirement on the kit, or on a suite's distribution nothing imports, ungated."""
    used: set[str] = set()
    for source in sources:
        for node in ast.walk(source.tree):
            if source.in_type_checking(node):
                continue
            for name in source.imported(node):
                used |= _imported_from(name, known)
    findings = set()
    for requirement in declared_requirements(project):
        if requirement.extra_gated:
            continue
        if requirement.key == _KIT:
            why = "a kit: nothing depends at run time on a kit"
        elif requirement.key not in used and _publishes_a_suite(requirement.name):
            why = (
                "which publishes a suite and the module imports nothing of it: nothing depends"
                " at run time on a suite"
            )
        else:
            continue
        message = f"declares `{requirement.name}`, {why}; move it to a development dependency"
        findings.add(message)
    return [Finding(root / "pyproject.toml", 1, 8, message) for message in sorted(findings)]


def _imported_from(name: str, known: Dependencies) -> frozenset[str]:
    """The distributions, by normalised name, whose code importing `name` may reach."""
    parts = name.split(".")
    providers = known.providers.get(parts[0], frozenset())
    if not providers:
        # Its own name: all that's known of a distribution that can't be read.
        return frozenset({normalised(parts[0])})
    if len(providers) == 1:
        return providers
    files = {key: _files_under(known.names.get(key, key), parts[0]) for key in providers}
    unlisted = {key for key, listed in files.items() if not listed}
    # The longest prefix some provider has: the rest is a name inside a module.
    for length in range(len(parts), 0, -1):
        found = {key for key, listed in files.items() if _has_module(listed, parts[:length])}
        if found:
            return frozenset(found | unlisted)
    return frozenset(unlisted)


def _files_under(name: str, top: str) -> list[tuple[str, ...]]:
    try:
        files = distribution(name).files or ()
    except PackageNotFoundError:
        return []
    return [f.parts for f in files if f.parts[0] == top or _module_name(f.parts[0]) == top]


def _has_module(files: list[tuple[str, ...]], parts: list[str]) -> bool:
    """Whether one of `files` is the module `parts`, its `__init__`, or, below the top level, is
    inside it: a bare shared namespace is nobody's."""
    depth = len(parts)
    for file in files:
        if list(file[: depth - 1]) != parts[:-1] or len(file) < depth:
            continue
        if len(file) == depth:
            if _module_name(file[-1]) == parts[-1]:
                return True
        elif file[depth - 1] == parts[-1] and (
            depth > 1 or (len(file) == 2 and _module_name(file[1]) == "__init__")
        ):
            return True
    return False


def _publishes_a_suite(name: str) -> bool:
    try:
        return bool(distribution(name).entry_points.select(group=GROUP))
    except PackageNotFoundError:
        return False


def check_installed(root: Path, project: Project) -> list[Finding]:
    """Every declared requirement without a marker that isn't installed: nothing maps it."""
    findings = []
    for requirement in declared_requirements(project):
        if requirement.marker:
            continue
        try:
            distribution(requirement.name)
        except PackageNotFoundError:
            findings.append(
                Finding(
                    root / "pyproject.toml",
                    1,
                    8,
                    f"declares `{requirement.name}`, which isn't installed: its import names and"
                    " dependencies can't be read; run uv sync",
                )
            )
    return findings


def check_cycles(root: Path, project: Project) -> list[Finding]:
    """Each declared dependency whose requirements, at any depth, reach back to the module."""
    name = project.distribution.metadata["Name"]
    own = normalised(name)
    starts = {r.key: r for r in declared_requirements(project)}
    findings = []
    for key in sorted(starts):
        chain = _path_back(starts[key], own)
        if chain:
            findings.append(
                Finding(
                    root / "pyproject.toml",
                    1,
                    8,
                    f"`{starts[key].name}` depends back on `{name}`: {' -> '.join(chain)}",
                )
            )
    return findings


def _path_back(start: Requirement, own: str) -> list[str] | None:
    """The shortest chain of requirements from `start` to `own`.

    An edge an extra gates is followed only when the requirement that led there requests it.
    """
    pending: deque[list[Requirement]] = deque([[start]])
    # Each distribution with the extras it was reached with: new extras may open new edges.
    seen: dict[str, frozenset[str]] = {start.key: start.extras}
    while pending:
        chain = pending.popleft()
        try:
            found = distribution(chain[-1].name)
        except PackageNotFoundError:
            continue  # not installed, so not followed
        for requirement in requirements(found):
            if not requirement.active(chain[-1].extras):
                continue
            if requirement.key == own:
                return [r.name for r in (*chain, requirement)]
            before = seen.get(requirement.key)
            if before is not None and requirement.extras <= before:
                continue
            seen[requirement.key] = (before or frozenset()) | requirement.extras
            pending.append([*chain, requirement])
    return None


def check_dependencies(
    root: Path, project: Project, sources: Sequence[SourceFile]
) -> list[Finding]:
    """Declarations and every import: what the shipped test and the harness run."""
    known = dependencies(project)
    imports = check_imports(
        sources, project.package, project.suite_packages, installed_suites(), known
    )
    return [
        *check_installed(root, project),
        *check_run_time(root, project, sources, known),
        *imports,
    ]


def test_every_import_is_allowed(project_root: Path, project: Project) -> None:
    findings = check_dependencies(project_root, project, project_sources(project))
    assert not findings, "\n".join(map(str, findings))


def test_no_declared_dependency_depends_back_on_the_module(
    project_root: Path, project: Project
) -> None:
    findings = check_cycles(project_root, project)
    assert not findings, "\n".join(map(str, findings))
