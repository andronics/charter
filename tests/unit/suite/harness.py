"""Run every clause's check on the conforming claimant with a patch over it.

Each clause of charter-v1 that has a suite module has an entry in CHECKS, calling the same pure
functions its tests assert on; test_harness.py fails on a module without one.
"""

import tempfile
from collections.abc import Callable
from pathlib import Path

from charter._discovery import Project, find_project
from charter._manifest import Manifest, read_manifest
from charter.suite import test_clause_01_record as clause_01
from charter.suite import test_clause_03_versioning as clause_03
from charter.suite import test_clause_04_configuration as clause_04
from charter.suite import test_clause_05_observability as clause_05
from charter.suite import test_clause_06_errors as clause_06
from charter.suite import test_clause_07_lifecycle as clause_07
from charter.suite import test_clause_08_dependencies as clause_08
from charter.suite._source import Finding, project_sources, setup_functions
from tests.unit.suite.builder import Patch, built

Check = Callable[[Path, Manifest, Project], list[Finding]]


def _clause_01(root: Path, manifest: Manifest, project: Project) -> list[Finding]:
    return [
        *clause_01.check_record(root, manifest.record),
        *clause_01.check_setup(root, manifest.setup, project_sources(project)),
    ]


def _clause_03(root: Path, manifest: Manifest, project: Project) -> list[Finding]:
    return clause_03.check_version(root, project)


def _clause_04(root: Path, manifest: Manifest, project: Project) -> list[Finding]:
    sources = project_sources(project)
    return clause_04.check_configuration(sources, setup_functions(manifest.setup, sources))


def _clause_05(root: Path, manifest: Manifest, project: Project) -> list[Finding]:
    sources = project_sources(project)
    setup = setup_functions(manifest.setup, sources)
    return [
        *clause_05.check_output(sources, setup),
        *clause_05.check_telemetry(sources),
        *clause_05.check_declared(root, project),
    ]


def _clause_06(root: Path, manifest: Manifest, project: Project) -> list[Finding]:
    sources = project_sources(project)
    return clause_06.check_errors(project.package, project.suite_packages, sources)


def _clause_07(root: Path, manifest: Manifest, project: Project) -> list[Finding]:
    return clause_07.check_lifecycle(project_sources(project))


def _clause_08(root: Path, manifest: Manifest, project: Project) -> list[Finding]:
    return [
        *clause_08.check_dependencies(root, project, project_sources(project)),
        *clause_08.check_cycles(root, project),
    ]


CHECKS: dict[int, Check] = {
    1: _clause_01,
    3: _clause_03,
    4: _clause_04,
    5: _clause_05,
    6: _clause_06,
    7: _clause_07,
    8: _clause_08,
}


# Checks that import every module of the claimant run only for their own cases: other
# clauses' patches hold imports that fail, and configuration that must not run here.
IMPORTING = frozenset({6})


def findings(patch: Patch, importing: int | None = None) -> dict[int, list[Finding]]:
    """Each clause's findings for the patched claimant; of IMPORTING, only `importing`."""
    with tempfile.TemporaryDirectory() as directory, built(Path(directory), patch) as root:
        manifest = read_manifest(root)
        project = find_project(root)
        return {
            clause: check(root, manifest, project)
            for clause, check in CHECKS.items()
            if clause not in IMPORTING or clause == importing
        }


def _listed(found: dict[int, list[Finding]]) -> str:
    return "\n".join(str(f) for each in found.values() for f in each) or "(no findings)"


def violates(clause: int, patch: Patch, fragment: str) -> None:
    """`clause`'s check reports `fragment`, under its own number, and every other stays clean."""
    found = findings(patch, clause)
    reported = [f for f in found.get(clause, []) if f.clause == clause and fragment in str(f)]
    assert reported, f"clause {clause} didn't report {fragment!r}:\n{_listed(found)}"
    others = {number: each for number, each in found.items() if number != clause and each}
    assert not others, f"other clauses reported:\n{_listed(others)}"


def passes(patch: Patch, importing: int | None = None) -> None:
    """No clause reports anything: a false positive guarded against, or a known gap."""
    found = findings(patch, importing)
    assert not any(found.values()), f"expected no findings:\n{_listed(found)}"
