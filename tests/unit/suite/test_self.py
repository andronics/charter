"""charter claims charter-v1 itself (design record 0002, open question 4).

The check functions are run over this project, not `python -m charter`, so that clause 3 can be
left out until 1.0.0: it passes 0.0.0, but the 0.1.0 rehearsal release would fail it, and this test
must not block that Release PR.
"""

import ast
import importlib
import inspect
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from types import ModuleType

import pytest

import charter.suite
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


def clause_modules() -> list[ModuleType]:
    paths = sorted(Path(charter.suite.__path__[0]).glob("test_clause_*.py"))
    return [importlib.import_module(f"charter.suite.{path.stem}") for path in paths]


def unwired(manifest: Manifest, project: Project, monkeypatch: pytest.MonkeyPatch) -> set[str]:
    """The check functions the suite's tests call that running the harness's CHECKS and clause 7's
    import half, as this file does, never reaches."""
    wanted: set[str] = set()
    called: set[str] = set()

    def record(name: str, check: Callable[..., object]) -> Callable[..., object]:
        def wrapper(*args: object) -> object:
            called.add(name)
            return check(*args)

        return wrapper

    for module in clause_modules():
        checks: set[str] = set()
        for name, test in list(vars(module).items()):
            if not name.startswith("test_"):
                continue
            used = {
                node.func.id
                for node in ast.walk(ast.parse(inspect.getsource(test)))
                if isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id.startswith("check_")
            }
            # A test that checks inline could not be run here, or by the harness.
            assert used, f"{module.__name__}.{name} calls no check_ function"
            checks |= used
        for check in checks:
            qualified = f"{module.__name__}.{check}"
            wanted.add(qualified)
            monkeypatch.setattr(module, check, record(qualified, getattr(module, check)))
    for each in CHECKS.values():  # clause 3's too: only whether it is reached matters here
        each(ROOT, manifest, project)
    clause_07.check_import(ROOT, project, project_sources(project))
    return wanted - called


def test_every_check_of_the_suite_is_wired_in(
    manifest: Manifest, project: Project, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert not unwired(manifest, project, monkeypatch)


def test_a_check_left_out_of_the_harness_is_noticed(
    manifest: Manifest, project: Project, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(CHECKS, 8, lambda root, manifest, project: [])
    assert unwired(manifest, project, monkeypatch) == {
        "charter.suite.test_clause_08_dependencies.check_cycles",
        "charter.suite.test_clause_08_dependencies.check_dependencies",
    }


def test_only_the_command_reads_the_working_directory(project: Project) -> None:
    reads = {"pathlib.Path.cwd", "os.getcwd", "os.getcwdb"}
    found = []
    for source in project_sources(project):
        for function in ast.walk(source.tree):
            if isinstance(function, ast.FunctionDef):
                found += [
                    f"{source.module}.{function.name}"
                    for node in ast.walk(function)
                    if isinstance(node, ast.Attribute) and source.qualified_names(node) & reads
                ]
    assert found == ["charter._cli.main"]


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
