"""Clause 1: the scope record and the manifest (design record 0001).

The runner has already checked the manifest against the schema. Whether the record gives one reason
to change is left to review.
"""

from collections.abc import Sequence
from pathlib import Path
from types import ModuleType

from charter._discovery import Project
from charter._manifest import Manifest
from charter.suite._source import Finding, SourceError, SourceFile, project_sources, resolve_setup


def check_record(root: Path, record: str | None) -> list[Finding]:
    if record is not None and (root / record).is_file():
        return []
    path = root / (record or "pyproject.toml")
    return [Finding(path, 1, 1, "no such file: [tool.charter] record names the scope record")]


def check_setup(root: Path, setup: Sequence[str], sources: Sequence[SourceFile]) -> list[Finding]:
    """Each setup entry names a function of the module: clauses 4, 5 and 7 exempt what it names."""
    findings = []
    for reference in setup:
        try:
            resolve_setup(reference, sources)
        except SourceError as error:
            findings.append(Finding(root / "pyproject.toml", 1, 1, f"setup {error}"))
    return findings


def test_the_scope_record_exists(project_root: Path, manifest: Manifest) -> None:
    findings = check_record(project_root, manifest.record)
    assert not findings, "\n".join(map(str, findings))


def test_every_setup_entry_names_a_function(
    project_root: Path, manifest: Manifest, project: Project, subject: ModuleType
) -> None:
    # `subject` first: a package that fails to import is reported as that, not as every entry.
    findings = check_setup(project_root, manifest.setup, project_sources(project))
    assert not findings, "\n".join(map(str, findings))
