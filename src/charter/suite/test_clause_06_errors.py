"""Clause 6: one exported base exception, and a category on every class (design record 0001).

Every module of the package is imported, except `__main__` and the suites the module publishes
itself, and its classes are collected through class bodies and base classes. Exception classes
(`BaseException` included, warnings not) must derive from one base, listed in the package's
`__all__` under its own name, and each one's `category`, read from the class, must be one of five
strings. A module that can't be imported fails, but one that imports a standard library module this
platform lacks (`msvcrt` on Linux) is for another platform and is left out. Nothing is imported
unless the import probe (`charter._probe`) imported every module and reported.

What no import would find is read from the source. A `__main__`'s exception classes must derive
from the module's base and have a category. A class statement inside a function whose base is any
exception class fails; naming that base may import the module it comes from, or ask a lazy one.

Classes are read through `type`'s own `__mro__` and `__dict__`, so no metaclass or descriptor of
the module's runs. Not seen: a class built by a call (`type(...)`) and kept in a function or a
container, one whose `__module__` names another package, and a class in a function or `__main__`
whose base is held in a variable the suite can't follow or can't be imported. That no instance
overrides its class's category, that no exception the module doesn't define escapes it and that no
message holds a secret are left to review.
"""

import ast
import builtins
import importlib
import sys
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType

from charter._discovery import Project
from charter._errors import describe
from charter._import_probe import not_for_this_platform
from charter._probe import probe
from charter.suite._source import Finding, SourceFile, project_sources, type_name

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
        qualname = _qualname_of(self.cls)
        # The last of a name's definitions; 1 for a class built by a call.
        lines = [node.lineno for name, node in _classes(self.source.tree) if name == qualname]
        return Finding(self.source.path, max(lines, default=1), 6, message)


@dataclass(frozen=True)
class _Written:
    """An exception or warning class statement in a `__main__`, which is never imported."""

    warning: bool
    has_category: bool = False
    problem: str | None = None


@dataclass
class _Main:
    """What a `__main__`'s names stand for, read from its source."""

    namespace: dict[str, object] = field(default_factory=dict)  # aliases of classes elsewhere
    classes: dict[str, _Written] = field(default_factory=dict)  # by qualified name, and aliases


def _is_main(module: str) -> bool:
    return "__main__" in module.split(".")


def _classes(node: ast.AST, prefix: str = "") -> Iterator[tuple[str, ast.ClassDef]]:
    """Every class statement under `node`, in order, by the `__qualname__` it would have."""
    for child in ast.iter_child_nodes(node):
        inner = prefix
        if isinstance(child, ast.ClassDef):
            yield f"{prefix}{child.name}", child
            inner = f"{prefix}{child.name}."
        elif isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef):
            inner = f"{prefix}{child.name}.<locals>."
        yield from _classes(child, inner)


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


def _qualname_of(cls: type) -> str:
    return _text(_of_type(cls, "__qualname__")) or "?"


def _qualified(cls: type) -> str:
    return f"{_module_of(cls)}.{_qualname_of(cls)}"


def _namespace(module: object) -> dict[str, object]:
    # object's own lookup: what a module puts in sys.modules in its place may define its own.
    return dict(object.__getattribute__(module, "__dict__"))


def _import_all(
    root: Path, project: Project, sources: Sequence[SourceFile]
) -> tuple[dict[str, _Module], list[Finding]]:
    """Each module by name, and a finding for each that can't be imported or read."""
    refusal = probe(root, project).refusal()
    if refusal is not None:
        # Imported here, it could end or hang the run: the new process did, or might have.
        init = next((s.path for s in sources if s.module == project.package), sources[0].path)
        return {}, [Finding(init, 1, 6, f"no module is imported to check its errors: {refusal}")]
    modules: dict[str, _Module] = {}
    findings = []
    # By the source model, not pkgutil, which misses a directory without __init__.py.
    for source in sources:
        if _is_main(source.module):
            continue  # read, never imported: it runs the program
        failed = "cannot be imported"
        try:
            module = importlib.import_module(source.module)
            failed = "cannot be read once imported"
            modules[source.module] = _Module(source, _namespace(module))
        except KeyboardInterrupt:
            raise
        except BaseException as error:  # sys.exit, a skip or pytest.exit would hide the module
            if failed == "cannot be imported" and not_for_this_platform(error):
                continue  # written for another platform: there is nothing here to check
            message = f"{failed}, so its errors aren't checked: {describe(error)}"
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
    name = type_name(base)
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
            f" {type_name(base.cls)!r} in {package}.__all__, bound to that class"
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
        return f"category is a {type_name(type(value))}, not a string on the class"
    return None if text in CATEGORIES else f"category is {text!r}"


def _check_categories(errors: Mapping[int, _Error]) -> list[Finding]:
    return [
        error.finding(f"`{_qualified(error.cls)}` {problem}: one of {', '.join(CATEGORIES)}")
        for error in errors.values()
        if (problem := _category_problem(error.cls))
    ]


def _import(name: str, skip: Sequence[str]) -> object:
    """The module `name`, or None: never a `__main__`, nor one of the suites in `skip`."""
    if _is_main(name) or any(within(name, suite) for suite in skip):
        return None
    try:
        return importlib.import_module(name)
    except KeyboardInterrupt:
        raise
    except BaseException:  # not there, or the module's own code on import
        return None


def _member(value: object, name: str) -> object:
    """A class's attribute from its dictionaries; of anything else, a guarded getattr."""
    if _is_class(value):
        assert isinstance(value, type)
        return next((_class_dict(c)[name] for c in _mro(value) if name in _class_dict(c)), None)
    try:
        # A package may provide it lazily, through __getattr__.
        return getattr(value, name, None)
    except KeyboardInterrupt:
        raise
    except BaseException:
        return None


def _resolve(name: str, namespace: Mapping[str, object], skip: Sequence[str]) -> object:
    """What a dotted name stands for, from `namespace`, else by import; or None."""
    first, *rest = name.split(".")
    if first in namespace:
        value = namespace[first]
    else:
        value = _import(first, skip) if rest else vars(builtins).get(first)
    path = first
    for part in rest:
        path = f"{path}.{part}"
        found = _member(value, part)
        if found is None and not _is_class(value):
            found = _import(path, skip)  # a submodule nothing has imported yet
        value = found
    return value


def _dotted(node: ast.expr) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _dotted(node.value)
        return f"{base}.{node.attr}" if base else None
    return None


def _objects(
    source: SourceFile, node: ast.expr, namespace: Mapping[str, object], skip: Sequence[str]
) -> list[object]:
    """What an expression naming something may stand for."""
    names = source.qualified_names(node)
    if names:
        # An import's target, or a name bound nowhere: a builtin, or from `import *`.
        return [_resolve(name, {} if "." in name else namespace, skip) for name in names]
    # Bound here without an import: only what `namespace` holds. A function's own local is unknown.
    written = _dotted(node)
    if written is None or source.is_local(node) or written.split(".")[0] not in namespace:
        return []
    return [_resolve(written, namespace, skip)]


def _base_classes(
    source: SourceFile, node: ast.expr, namespace: Mapping[str, object], skip: Sequence[str]
) -> list[type]:
    """The classes a class statement's base may be."""
    if isinstance(node, ast.Subscript):  # Base[int]
        node = node.value
    found = _objects(source, node, namespace, skip)
    return [value for value in found if _is_class(value) and isinstance(value, type)]


def _written_base(
    source: SourceFile, node: ast.expr, main: _Main, prefix: str = ""
) -> _Written | None:
    """The `__main__`'s own class a base names, if it is one."""
    if isinstance(node, ast.Subscript):
        node = node.value
    written = _dotted(node)
    if written is None or source.qualified_names(node) or source.is_local(node):
        return None
    return main.classes.get(f"{prefix}{written}") or main.classes.get(written)


def _outside_functions(node: ast.AST, prefix: str = "") -> Iterator[tuple[str, ast.stmt]]:
    """Each statement that runs on import, in order, with the class it is in as a prefix."""
    for child in ast.iter_child_nodes(node):
        if isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        if isinstance(child, ast.stmt):
            yield prefix, child
        inner = f"{prefix}{child.name}." if isinstance(child, ast.ClassDef) else prefix
        yield from _outside_functions(child, inner)


def _category_binding(node: ast.ClassDef) -> ast.AST | None:
    """What the class body last binds `category` to: a value, or a def."""
    bound: ast.AST | None = None
    pending: list[ast.AST] = list(node.body)
    while pending:
        statement = pending.pop(0)
        if isinstance(statement, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            if statement.name == "category":
                bound = statement
            continue
        targets: list[ast.expr] = []
        if isinstance(statement, ast.Assign):
            targets = statement.targets
        elif isinstance(statement, ast.AnnAssign) and statement.value is not None:
            targets = [statement.target]
        if any(isinstance(t, ast.Name) and t.id == "category" for t in targets):
            assert isinstance(statement, ast.Assign | ast.AnnAssign)
            bound = statement.value
        else:  # under `if`, `try` or `match`
            pending[:0] = [
                child
                for child in ast.iter_child_nodes(statement)
                if isinstance(child, ast.stmt | ast.excepthandler | ast.match_case)
            ]
    return bound


def _written_category(
    source: SourceFile, node: ast.ClassDef, main: _Main, prefix: str, skip: Sequence[str]
) -> tuple[bool, str | None]:
    """Whether the class has a `category`, its own or inherited, and what is wrong with it."""
    bound = _category_binding(node)
    if bound is not None:
        if isinstance(bound, ast.Constant):
            values: list[object] = [bound.value]
        elif isinstance(bound, ast.Name | ast.Attribute):
            values = _objects(source, bound, main.namespace, skip)
        else:
            values = []
        texts = [text for value in values if (text := _text(value)) is not None]
        if not texts:
            return True, "category can't be read from __main__: write the string"
        wrong = [text for text in texts if text not in CATEGORIES]
        return True, f"category is {wrong[0]!r}" if wrong else None
    for base in node.bases:
        written = _written_base(source, base, main, prefix)
        if written is not None:
            if written.has_category:
                return True, written.problem
            continue
        for cls in _base_classes(source, base, main.namespace, skip):
            if any("category" in _class_dict(each) for each in _mro(cls)):
                return True, _category_problem(cls)
    return False, "has no category"


def _read_main(
    source: SourceFile, errors: Mapping[int, _Error], skip: Sequence[str]
) -> tuple[_Main, list[Finding]]:
    """A `__main__`'s exception classes, checked from its source: importing it runs the program."""
    main = _Main()
    findings: list[Finding] = []
    for prefix, node in _outside_functions(source.tree):
        if isinstance(node, ast.Assign) and not prefix:
            # `Alias = Base`, so that a class under the alias is still seen.
            written = _written_base(source, node.value, main)
            classes = _base_classes(source, node.value, main.namespace, skip)
            for target in node.targets:
                if isinstance(target, ast.Name) and written is not None:
                    main.classes[target.id] = written
                elif isinstance(target, ast.Name) and classes:
                    main.namespace[target.id] = classes[0]
        if not isinstance(node, ast.ClassDef):
            continue
        qualname = f"{prefix}{node.name}"
        local = [w for b in node.bases if (w := _written_base(source, b, main, prefix))]
        others = [c for b in node.bases for c in _base_classes(source, b, main.namespace, skip)]
        if any(w.warning for w in local) or any(_inherits(c, Warning) for c in others):
            main.classes[qualname] = _Written(warning=True)
            continue
        if not local and not any(_is_error(c) for c in others):
            continue
        has_category, problem = _written_category(source, node, main, prefix, skip)
        main.classes[qualname] = _Written(False, has_category, problem)
        # Under a class of this file: that one is reported, if it is outside the module's base.
        if not local and not any(id(e) in errors for c in others for e in _mro(c)):
            message = (
                f"`{qualname}` in __main__ doesn't derive from the module's base exception, and"
                " can't be exported as one: derive it from the base"
            )
            findings.append(Finding(source.path, node.lineno, 6, message))
        if problem:
            message = f"`{qualname}` in __main__ {problem}: one of {', '.join(CATEGORIES)}"
            findings.append(Finding(source.path, node.lineno, 6, message))
    return main, findings


def _check_functions(
    sources: Sequence[SourceFile],
    modules: Mapping[str, _Module],
    mains: Mapping[str, _Main],
    skip: Sequence[str],
) -> list[Finding]:
    """Every class statement inside a function that makes an exception class."""
    findings = []
    for source in sources:
        main = mains.get(source.module, _Main())
        module = modules.get(source.module)
        namespace = module.namespace if module else main.namespace
        for qualname, node in _classes(source.tree):
            if "<locals>" not in qualname:
                continue
            local = [(b, w) for b in node.bases if (w := _written_base(source, b, main))]
            others = [c for b in node.bases for c in _base_classes(source, b, namespace, skip)]
            if any(w.warning for _, w in local) or any(_inherits(c, Warning) for c in others):
                continue
            names = [type_name(c) for c in others if _is_error(c)]
            names += [name for b, _ in local if (name := _dotted(b))]
            if names:
                message = (
                    f"`class {node.name}` inside a function derives from `{names[0]}`: define"
                    " exception classes outside functions"
                )
                findings.append(Finding(source.path, node.lineno, 6, message))
    return findings


def check_errors(root: Path, project: Project, sources: Sequence[SourceFile]) -> list[Finding]:
    """Modules that can't be imported, then every exception class that breaks the clause."""
    package, skip = project.package, project.suite_packages
    modules, findings = _import_all(root, project, sources)
    errors = _defined_errors(package, skip, modules)
    mains: dict[str, _Main] = {}
    for source in sources:
        if _is_main(source.module):
            mains[source.module], found = _read_main(source, errors, skip)
            findings += found
    return [
        *findings,
        *_check_base(package, errors, modules),
        *_check_categories(errors),
        *_check_functions(sources, modules, mains, skip),
    ]


# `subject` first: a package that fails to import is reported as that, not module by module.
def test_errors_derive_from_one_exported_base_and_each_has_a_category(
    project_root: Path, project: Project, subject: ModuleType
) -> None:
    findings = check_errors(project_root, project, project_sources(project))
    assert not findings, "\n".join(map(str, findings))
