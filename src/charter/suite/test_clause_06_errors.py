"""Clause 6: one exported base exception, and a category on every class (design record 0001).

Every module of the package is imported, except `__main__` and the suites the module publishes
itself, and its classes are collected through class bodies and base classes. Exception classes
(`BaseException` included, warnings not) must derive from one base, listed in the package's
`__all__` under its own name, and each one's `category`, read from the class, must be one of five
strings. A class statement inside a function whose base is one of those errors or a builtin
exception fails too, as no import would find it. A module that can't be imported fails.

Classes are read through `type`'s own `__mro__` and `__dict__`, so no metaclass or descriptor of
the module's runs. Not seen: a class built by a call (`type(...)`) and kept in a function or a
container, one whose `__module__` names another package, and a function's class whose base is held
in a local variable. That no instance overrides its class's category, that no exception the module
doesn't define escapes it and that no message holds a secret are left to review.
"""

import ast
import builtins
import importlib
import sys
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from types import ModuleType

from charter._discovery import Project
from charter.suite._source import Finding, SourceFile, project_sources

CATEGORIES = ("invalid", "not_found", "conflict", "unavailable", "failed")


@dataclass(frozen=True)
class _Module:
    source: SourceFile
    namespace: Mapping[str, object]


@dataclass(frozen=True)
class _Error:
    """An exception class the package defines, and the file to report it against."""

    cls: type
    source: SourceFile

    def finding(self, message: str) -> Finding:
        name = _name_of(self.cls)
        line = next(
            (
                node.lineno
                for node in ast.walk(self.source.tree)
                if isinstance(node, ast.ClassDef) and node.name == name
            ),
            1,  # built by a call
        )
        return Finding(self.source.path, line, 6, message)


def within(name: str, package: str) -> bool:
    """Whether the dotted `name` is `package` or inside it, by whole parts."""
    return name == package or name.startswith(f"{package}.")


def _of_type(cls: type, attribute: str) -> object:
    """`cls.<attribute>` as `type` itself answers, running no metaclass of the module's."""
    return type.__dict__[attribute].__get__(cls)


def _mro(cls: type) -> tuple[type, ...]:
    return _of_type(cls, "__mro__")  # type: ignore[return-value]  # type.__mro__ is a tuple of types


def _class_dict(cls: type) -> Mapping[str, object]:
    return _of_type(cls, "__dict__")  # type: ignore[return-value]  # type.__dict__ is a mapping


def _is_class(value: object) -> bool:
    # type(), not isinstance: a proxy's __class__ is the module's code.
    return issubclass(type(value), type)


def _inherits(cls: type, base: type) -> bool:
    # By identity: `in` and issubclass could run a metaclass's __eq__ or __subclasscheck__.
    return any(each is base for each in _mro(cls))


def _is_error(cls: type) -> bool:
    return _inherits(cls, BaseException) and not _inherits(cls, Warning)


def _text(value: object) -> str | None:
    """A str, or str subclass, as a plain str, running none of its methods."""
    return str.__str__(value) if issubclass(type(value), str) else None


def _module_of(cls: type) -> str:
    return _text(_class_dict(cls).get("__module__")) or ""


def _name_of(cls: type) -> str:
    return _text(_of_type(cls, "__name__")) or "?"


def _qualified(cls: type) -> str:
    return f"{_module_of(cls)}.{_text(_of_type(cls, '__qualname__'))}"


def _describe(error: BaseException) -> str:
    name = _name_of(type(error))
    try:
        return f"{name}: {error}"
    except KeyboardInterrupt:
        raise
    except BaseException:  # the module's own __str__
        return name


def _namespace(module: object) -> dict[str, object]:
    # object's own lookup: what a module puts in sys.modules in its place may define its own.
    return dict(object.__getattribute__(module, "__dict__"))


def _import_all(sources: Sequence[SourceFile]) -> tuple[dict[str, _Module], list[Finding]]:
    """Each module by name, and a finding for each that can't be imported or read."""
    modules: dict[str, _Module] = {}
    findings = []
    # By the source model, not pkgutil, which misses a directory without __init__.py.
    for source in sources:
        if "__main__" in source.module.split("."):
            continue  # read, never imported: it runs the program
        failed = "cannot be imported"
        try:
            module = importlib.import_module(source.module)
            failed = "cannot be read once imported"
            modules[source.module] = _Module(source, _namespace(module))
        except KeyboardInterrupt:
            raise
        except BaseException as error:  # sys.exit, a skip or pytest.exit would hide the module
            message = f"{failed}, so its errors aren't checked: {_describe(error)}"
            findings.append(Finding(source.path, 1, 6, message))
    return modules, findings


def _defined_errors(
    package: str, own_suites: Sequence[str], modules: Mapping[str, _Module]
) -> dict[int, _Error]:
    """Every exception class the package defines, exported or not, by id."""
    errors: dict[int, _Error] = {}
    seen: set[int] = set()  # ids: hashing a class could run its metaclass
    for module in modules.values():
        pending = list(module.namespace.values())
        while pending:
            value = pending.pop()
            if not _is_class(value) or id(value) in seen:
                continue
            assert isinstance(value, type)
            seen.add(id(value))
            # The bases too: a base deleted from its module is still the module's error.
            pending += _mro(value)[1:]
            name = _module_of(value)
            if not within(name, package) or any(within(name, suite) for suite in own_suites):
                continue
            pending += _class_dict(value).values()
            if _is_error(value):
                errors[id(value)] = _Error(value, modules.get(name, module).source)
    return errors


def _exported(base: type, package: str, namespace: Mapping[str, object]) -> bool:
    """Whether `__all__` lists the base's own name, and that name is the base itself."""
    name = _name_of(base)
    try:
        entries: Iterable[object] = namespace.get("__all__", ())  # type: ignore[assignment]  # a non-iterable raises, below
        if not any(_text(entry) == name for entry in entries):
            return False
        # getattr only when the name isn't bound: a package may export lazily, by __getattr__.
        found = namespace[name] if name in namespace else getattr(sys.modules[package], name)
    except KeyboardInterrupt:
        raise
    except BaseException:  # the module's own __iter__ or __getattr__
        return False
    return found is base


def _check_base(
    package: str, errors: Mapping[int, _Error], modules: Mapping[str, _Module]
) -> list[Finding]:
    """At most one error without another of the module's above it, and that one exported."""
    bases = sorted(
        (e for e in errors.values() if not any(id(b) in errors for b in _mro(e.cls)[1:])),
        key=lambda e: _qualified(e.cls),
    )
    if len(bases) > 1:
        names = ", ".join(f"`{_qualified(e.cls)}`" for e in bases)
        return [
            e.finding(
                f"`{_qualified(e.cls)}` is one of {len(bases)} base exceptions ({names}): derive"
                " every exception class from one"
            )
            for e in bases
        ]
    # A package that can't be imported is already a finding.
    if not bases or package not in modules:
        return []
    base = bases[0]
    if _exported(base.cls, package, modules[package].namespace):
        return []
    return [
        base.finding(
            f"the base exception `{_qualified(base.cls)}` isn't exported: list"
            f" {_name_of(base.cls)!r} in {package}.__all__, bound to that class"
        )
    ]


def _category_problem(cls: type) -> str | None:
    """Read from the class's dictionaries: a property or other descriptor is not run."""
    for each in _mro(cls):
        namespace = _class_dict(each)
        if "category" in namespace:
            break
    else:
        return "has no category"
    value = namespace["category"]
    text = _text(value)
    if text is None:
        return f"category is a {_name_of(type(value))}, not a string on the class"
    return None if text in CATEGORIES else f"category is {text!r}"


def _check_categories(errors: Mapping[int, _Error]) -> list[Finding]:
    return [
        error.finding(f"`{_qualified(error.cls)}` {problem}: one of {', '.join(CATEGORIES)}")
        for error in errors.values()
        if (problem := _category_problem(error.cls))
    ]


def _resolve(name: str, namespace: Mapping[str, object]) -> object:
    """What a dotted name stands for, from `namespace`, else an imported module; or None."""
    first, *rest = name.split(".")
    if first in namespace:
        value = namespace[first]
    else:
        value = sys.modules.get(first, vars(builtins).get(first))
    for part in rest:
        if _is_class(value):
            assert isinstance(value, type)
            value = next(
                (_class_dict(c)[part] for c in _mro(value) if part in _class_dict(c)), None
            )
        elif issubclass(type(value), ModuleType):
            # The module type's own dictionary: a subclass's __dict__ property isn't run.
            value = vars(ModuleType)["__dict__"].__get__(value).get(part)
        else:
            return None
    return value


def _dotted(node: ast.expr) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _dotted(node.value)
        return f"{base}.{node.attr}" if base else None
    return None


def _base_classes(
    source: SourceFile, node: ast.expr, namespace: Mapping[str, object]
) -> list[type]:
    """The classes a class statement's base may be."""
    if isinstance(node, ast.Subscript):  # Base[int]
        node = node.value
    names = source.qualified_names(node)
    if names:
        # An import's target, or a name bound nowhere: a builtin, or from `import *`.
        found = [_resolve(name, {} if "." in name else namespace) for name in names]
    else:
        # Bound here without an import. A function's own local stays unknown.
        written = _dotted(node)
        if written is None or source.is_local(node):
            return []
        found = [_resolve(written, namespace)]
    return [value for value in found if _is_class(value) and isinstance(value, type)]


def _classes_in_functions(tree: ast.Module) -> list[ast.ClassDef]:
    found = {
        node
        for function in ast.walk(tree)
        if isinstance(function, ast.FunctionDef | ast.AsyncFunctionDef)
        for statement in function.body
        for node in ast.walk(statement)
        if isinstance(node, ast.ClassDef)
    }
    return sorted(found, key=lambda node: node.lineno)


def _check_functions(
    sources: Sequence[SourceFile], errors: Mapping[int, _Error], modules: Mapping[str, _Module]
) -> list[Finding]:
    """Every class statement inside a function that makes an exception class."""
    builtin = {id(v) for v in vars(builtins).values() if isinstance(v, type) and _is_error(v)}
    findings = []
    for source in sources:
        module = modules.get(source.module)
        namespace = module.namespace if module else {}
        for node in _classes_in_functions(source.tree):
            bases = [c for b in node.bases for c in _base_classes(source, b, namespace)]
            if any(_inherits(c, Warning) for c in bases):
                continue
            for base in bases:
                if id(base) in errors or id(base) in builtin:
                    message = (
                        f"`class {node.name}` inside a function derives from"
                        f" `{_name_of(base)}`: define exception classes outside functions"
                    )
                    findings.append(Finding(source.path, node.lineno, 6, message))
                    break
    return findings


def check_errors(
    package: str, own_suites: Iterable[str], sources: Sequence[SourceFile]
) -> list[Finding]:
    """Modules that can't be imported, then every exception class that breaks the clause."""
    modules, findings = _import_all(sources)
    errors = _defined_errors(package, tuple(own_suites), modules)
    return [
        *findings,
        *_check_base(package, errors, modules),
        *_check_categories(errors),
        *_check_functions(sources, errors, modules),
    ]


# `subject` first: a package that fails to import is reported as that, not module by module.
def test_errors_derive_from_one_exported_base_and_each_has_a_category(
    project: Project, subject: ModuleType
) -> None:
    findings = check_errors(project.package, project.suite_packages, project_sources(project))
    assert not findings, "\n".join(map(str, findings))
