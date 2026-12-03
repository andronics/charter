"""charter claims charter-v1 itself (design record 0002, open question 4).

The check functions are run over this project, not `python -m charter`, so that clause 3 can be
left out until 1.0.0: it passes 0.0.0, but the 0.1.0 rehearsal release would fail it, and this test
must not block that Release PR.
"""

from dataclasses import replace
from pathlib import Path

import pytest

from charter._discovery import Project, find_project
from charter._manifest import Manifest, read_manifest
from charter.suite import test_clause_01_record as clause_01
from charter.suite import test_clause_07_lifecycle as clause_07
from charter.suite._source import Finding, project_sources
from tests.unit.suite.harness import CHECKS

ROOT = Path(__file__).parents[3]


@pytest.fixture(scope="module")
def manifest() -> Manifest:
    return read_manifest(ROOT)


@pytest.fixture(scope="module")
def project() -> Project:
    return find_project(ROOT)


def listed(findings: list[Finding]) -> str:
    return "\n".join(map(str, findings))


def test_the_claim(manifest: Manifest) -> None:
    assert manifest == Manifest(
        contracts=("charter-v1",),
        record="docs/design/0003-charter-scope.md",
        setup=("charter._cli:main",),
    )


@pytest.mark.parametrize("clause", sorted(set(CHECKS) - {3}))
def test_charter_meets_the_clause(clause: int, manifest: Manifest, project: Project) -> None:
    findings = CHECKS[clause](ROOT, manifest, project)
    assert not findings, listed(findings)


def test_importing_charter_does_nothing(project: Project) -> None:
    findings = clause_07.check_import(ROOT, project, project_sources(project))
    assert not findings, listed(findings)


def test_the_runners_main_must_be_listed(manifest: Manifest, project: Project) -> None:
    # It alone reads the environment, to take pytest's variables out of it for the run.
    findings = CHECKS[4](ROOT, replace(manifest, setup=()), project)
    assert {finding.path.name for finding in findings} == {"_cli.py"}, listed(findings)


def test_the_surface_writer_cannot_be_listed(project: Project) -> None:
    # It is in the suite charter publishes, which clauses 4 to 8 don't bind: there is nothing to
    # exempt, and clause 1 takes a setup function only from the source those clauses bind.
    findings = clause_01.check_setup(ROOT, ["charter.suite.surface:main"], project_sources(project))
    assert "defined outside the package's source" in listed(findings)
