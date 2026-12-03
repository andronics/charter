"""Clause 4: the environment is read only in a setup function (design record 0001).

Setup functions are exempt in their bodies only: a default or a decorator runs at import. Read,
never run, so an indirect read isn't seen: `getattr(os, "environ")`, `os.path.expandvars`, `os`
assigned to another name. That values arrive as typed records is left to review.
"""

import ast
from collections.abc import Sequence
from types import ModuleType

from charter._discovery import Project
from charter._manifest import Manifest
from charter.suite._source import (
    Finding,
    SetupFunction,
    SourceFile,
    exempt,
    project_sources,
    setup_functions,
)

_READS = frozenset({"os.environ", "os.environb", "os.getenv", "os.getenvb"})
_ADVICE = "outside a setup function; take it as a parameter of one"


def check_configuration(
    sources: Sequence[SourceFile], setup: Sequence[SetupFunction]
) -> list[Finding]:
    """Every import or use of the environment that isn't in a setup function's body."""
    findings: list[Finding] = []
    for source in sources:
        found = {
            (getattr(node, "lineno", 1), what)
            for node in ast.walk(source.tree)
            for what in _reads(source, node)
            if not exempt(node, setup)
        }
        findings += [
            Finding(source.path, line, 4, f"{what} {_ADVICE}") for line, what in sorted(found)
        ]
    return findings


def _reads(source: SourceFile, node: ast.AST) -> list[str]:
    # The import is reported too: it binds the object where another module can take it from.
    if isinstance(node, ast.ImportFrom):
        if node.level or node.module != "os":
            return []
        if any(alias.name == "*" for alias in node.names):
            return ["`from os import *`"]
        return [f"`os.{a.name}`" for a in node.names if f"os.{a.name}" in _READS]
    if isinstance(node, ast.Attribute) or (
        isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load)
    ):
        return [f"`{name}`" for name in source.qualified_names(node) & _READS]
    return []


# `subject` first: a package that fails to import is reported as that, not as every read in a
# setup function that then couldn't be resolved.
def test_the_environment_is_read_only_in_setup_functions(
    manifest: Manifest, project: Project, subject: ModuleType
) -> None:
    sources = project_sources(project)
    findings = check_configuration(sources, setup_functions(manifest.setup, sources))
    assert not findings, "\n".join(map(str, findings))
