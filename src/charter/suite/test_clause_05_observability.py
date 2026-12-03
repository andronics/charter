"""Clause 5: nothing prints, configures logging or uses another logger outside setup (record 0001).

A module logs through `logging.getLogger(__name__)` or a logger under it, so the root logger (the
`logging` module's level functions, `logging.root`, `getLogger()`) and a literal name outside the
package are findings. A name that isn't a literal is trusted, and `.parent`, `.root`, `manager` or
`getLogger` bound to another name are not seen.

OpenTelemetry's SDK and exporters are never imported, in setup functions either, nor declared as
dependencies. Read, never run, so these are not seen: a bound method called by another name,
`getattr`, other attributes such as `disabled` or `level`, writing to `sys.stdout`. The receiver's
type isn't known, so `setLevel` and the other methods, `.handlers` and `.propagate` are found on any
object, except `.handlers` and `.propagate` of `self` itself: those are the class's own unless its
class names `logging.Logger` or `RootLogger` as a base, so a Logger subclass through a base of its
own, or a `self` that is rebound or outside a class, is not seen. That no record holds a secret is
left to review.
"""

import ast
import re
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType

from charter._discovery import Project
from charter._manifest import Manifest
from charter.suite._metadata import declared_requirements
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
# What logs through, or is, the root logger.
_ROOT = frozenset(
    f"logging.{name}"
    for name in (
        *("critical", "debug", "error", "exception", "fatal", "info", "log", "warn", "warning"),
        "root",
    )
)
_METHODS = frozenset({"addHandler", "removeHandler", "setLevel", "setFormatter"})
_ATTRIBUTES = frozenset({"handlers", "propagate"})
# Every method of list that changes it in place.
_MUTATORS = frozenset({"append", "clear", "extend", "insert", "pop", "remove", "reverse", "sort"})
_LOGGERS = frozenset({"logging.Logger", "logging.RootLogger"})
# opentelemetry-sdk, its extensions and every exporter, after name normalisation.
_FORBIDDEN_DISTRIBUTIONS = re.compile(r"opentelemetry_(sdk|exporter)(_|$)")
_FORBIDDEN = ("opentelemetry.sdk", "opentelemetry.exporter")
_ADVICE = "outside a setup function; the application configures output"
_OWN_LOGGER = "outside a setup function; log through logging.getLogger(__name__)"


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
    if isinstance(node, ast.ImportFrom):
        # Imported, it can be re-exported and called by another module, where it isn't seen.
        imported = set(source.imported(node))
        messages += [f"`{name}` {_ADVICE}" for name in sorted(imported & _FUNCTIONS)]
        messages += [f"`{name}` {_OWN_LOGGER}" for name in sorted(imported & _ROOT)]
    if isinstance(node, ast.Attribute) or (
        isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load)
    ):
        names = source.qualified_names(node)
        if names & _PRINT:
            messages.append("`print`: log through logging.getLogger(__name__)")
        messages += [f"`{name}` {_ADVICE}" for name in names & _FUNCTIONS]
        # `log`, `error` and `root` are common names: a bound one isn't a star import's.
        own = source.qualified_names(node, bound_stars=False)
        messages += [f"`{name}` {_OWN_LOGGER}" for name in own & _ROOT]
    messages += _other_logger(source, node)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        method = node.func.attr
        target = node.func.value
        if method in _METHODS:
            messages.append(f"`{method}` {_ADVICE}")
        elif (
            method in _MUTATORS
            and isinstance(target, ast.Attribute)
            and target.attr == "handlers"
            and not _own(source, target)
        ):
            messages.append(f"`handlers.{method}` {_ADVICE}")
    # Assigned or deleted, whole or by index.
    if isinstance(node, ast.Attribute | ast.Subscript) and not isinstance(node.ctx, ast.Load):
        target = node.value if isinstance(node, ast.Subscript) else node
        if (
            isinstance(target, ast.Attribute)
            and target.attr in _ATTRIBUTES
            and not _own(source, target)
        ):
            messages.append(f"sets `.{target.attr}` {_ADVICE}")
    return messages


def _other_logger(source: SourceFile, node: ast.AST) -> list[str]:
    """A `getLogger` call for the root logger, or for a literal name outside the package."""
    if not (
        isinstance(node, ast.Call) and "logging.getLogger" in source.qualified_names(node.func)
    ):
        return []
    # `**options` may name it: unknown, as any other expression is.
    given = [*node.args[:1], *(k.value for k in node.keywords if k.arg in ("name", None))]
    name = given[0] if given else ast.Constant(None)
    if not (isinstance(name, ast.Constant) and isinstance(name.value, str | None)):
        return []
    if name.value is None or name.value == "":
        return [f"`getLogger` gives the root logger {_OWN_LOGGER}"]
    package = source.module.partition(".")[0]
    if f"{name.value}.".startswith(f"{package}."):
        return []
    return [f"`getLogger({name.value!r})` names a logger that isn't the module's, {_OWN_LOGGER}"]


def _own(source: SourceFile, attribute: ast.Attribute) -> bool:
    """Whether `self.x` is the class's own attribute: its class doesn't name a Logger as a base."""
    if not (isinstance(attribute.value, ast.Name) and attribute.value.id == "self"):
        return False
    owner = source.enclosing_class(attribute)
    return owner is None or not any(source.qualified_names(b) & _LOGGERS for b in owner.bases)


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


def check_declared(root: Path, project: Project) -> list[Finding]:
    """Every declared OpenTelemetry SDK or exporter distribution, extras included."""
    return [
        Finding(
            root / "pyproject.toml",
            1,
            5,
            f"declares `{requirement.name}`: the application picks the OpenTelemetry SDK and"
            " exporter; depend on opentelemetry-api",
        )
        for requirement in declared_requirements(project)
        if _FORBIDDEN_DISTRIBUTIONS.match(requirement.key)
    ]


def test_no_opentelemetry_sdk_or_exporter_is_declared(project_root: Path, project: Project) -> None:
    findings = check_declared(project_root, project)
    assert not findings, "\n".join(map(str, findings))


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
