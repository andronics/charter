"""Clause 5: nothing prints or configures logging outside setup (design record 0001).

OpenTelemetry's SDK and exporters are never imported, in setup functions either. Read, never run,
so these are not seen: a bound method called by another name, `getattr`, `handlers.append`, other
attributes such as `disabled` or `level`, writing to `sys.stdout`. The receiver's type isn't known,
so `setLevel` and the other methods, `.handlers` and `.propagate` are found on any object. That no
record holds a secret is left to review.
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

_PRINT = frozenset({"print", "builtins.print"})
_FUNCTIONS = frozenset(
    {
        "logging.basicConfig",
        "logging.disable",
        "logging.config.dictConfig",
        "logging.config.fileConfig",
    }
)
_METHODS = frozenset({"addHandler", "removeHandler", "setLevel", "setFormatter"})
_ATTRIBUTES = frozenset({"handlers", "propagate"})
_FORBIDDEN = ("opentelemetry.sdk", "opentelemetry.exporter")
_ADVICE = "outside a setup function; the application configures output"


def check_output(sources: Sequence[SourceFile], setup: Sequence[SetupFunction]) -> list[Finding]:
    """Every print and logging configuration that isn't in a setup function's body."""
    findings: list[Finding] = []
    for source in sources:
        found = {
            (getattr(node, "lineno", 1), message)
            for node in ast.walk(source.tree)
            for message in _output(source, node)
            if not exempt(node, setup)
        }
        findings += [Finding(source.path, line, 5, message) for line, message in sorted(found)]
    return findings


def _output(source: SourceFile, node: ast.AST) -> list[str]:
    messages: list[str] = []
    if isinstance(node, ast.Attribute) or (
        isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load)
    ):
        names = source.qualified_names(node)
        if names & _PRINT:
            messages.append("`print`: log through logging.getLogger(__name__)")
        messages += [f"`{name}` {_ADVICE}" for name in names & _FUNCTIONS]
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        method = node.func.attr
        if method in _METHODS:
            messages.append(f"`{method}` {_ADVICE}")
        elif method == "clear" and _is_attribute(node.func.value, "handlers"):
            messages.append(f"`handlers.clear` {_ADVICE}")
    # Assigned or deleted, whole or by index.
    if isinstance(node, ast.Attribute | ast.Subscript) and not isinstance(node.ctx, ast.Load):
        target = node.value if isinstance(node, ast.Subscript) else node
        if isinstance(target, ast.Attribute) and target.attr in _ATTRIBUTES:
            messages.append(f"sets `.{target.attr}` {_ADVICE}")
    return messages


def _is_attribute(node: ast.expr, name: str) -> bool:
    return isinstance(node, ast.Attribute) and node.attr == name


def check_telemetry(sources: Sequence[SourceFile]) -> list[Finding]:
    """Every import of an OpenTelemetry SDK or exporter, TYPE_CHECKING blocks included."""
    findings: list[Finding] = []
    for source in sources:
        found = {
            (getattr(node, "lineno", 1), package)
            for node in ast.walk(source.tree)
            for name in source.imported(node)
            for package in _FORBIDDEN
            if f"{name}.".startswith(f"{package}.")
        }
        findings += [
            Finding(source.path, line, 5, f"imports `{package}`: use the OpenTelemetry API only")
            for line, package in sorted(found)
        ]
    return findings


def test_nothing_prints_or_configures_logging_outside_setup_functions(
    manifest: Manifest, project: Project, subject: ModuleType
) -> None:
    # `subject` first, as for clause 4.
    sources = project_sources(project)
    findings = [
        *check_output(sources, setup_functions(manifest.setup, sources)),
        *check_telemetry(sources),
    ]
    assert not findings, "\n".join(map(str, findings))
