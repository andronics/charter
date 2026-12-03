"""The source model charter-v1's checks share: files, aliases, TYPE_CHECKING, setup functions.

Source is read and parsed, never imported, so `__main__.py` is checked without running it (0002,
decision 18). Only resolving a setup function imports, and only the module the manifest names.
"""

import ast
import importlib
import importlib.util
import inspect
import os
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from types import FunctionType, MethodType

from charter._discovery import Project
from charter._errors import InvalidError

type FunctionNode = ast.FunctionDef | ast.AsyncFunctionDef

_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)
_SCOPES = (*_FUNCTIONS, ast.ClassDef)
_COMPREHENSIONS = (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)
_TYPE_CHECKING = frozenset({"typing.TYPE_CHECKING", "typing_extensions.TYPE_CHECKING"})
_DUNDER_IMPORTS = frozenset({"__import__", "builtins.__import__", "importlib.__import__"})
_IMPORT_CALLS = _DUNDER_IMPORTS | {"importlib.import_module"}
# `__import__(name, globals, locals, fromlist, level)`
_LEVEL = 4
# A key no identifier can be: the bases of a scope's `from x import *`.
_STAR = "*"
# Enough for any real stack of decorators; a bound stops a pathological __wrapped__ chain.
_MAX_UNWRAP = 100


class SourceError(InvalidError):
    """The package's source, or a setup function the manifest names, can't be read."""


def type_name(cls: type) -> str:
    """A class's name as `type` itself holds it, running no metaclass or str subclass."""
    return str.__str__(type.__dict__["__name__"].__get__(cls))


def describe(error: BaseException) -> str:
    """`Type: message` for an error the claimant raised, whose own `__str__` may raise too."""
    name = type_name(type(error))
    try:
        return f"{name}: {error}"
    except KeyboardInterrupt:
        raise
    except BaseException:
        return name


@dataclass(frozen=True)
class Finding:
    """One place a module breaks a clause."""

    path: Path
    line: int
    clause: int
    message: str

    def __str__(self) -> str:
        return f"{self.path}:{self.line}: clause {self.clause}: {self.message}"


@dataclass(frozen=True)
class SourceFile:
    """One parsed file of the package, and what its names mean."""

    path: Path
    module: str
    tree: ast.Module

    @cached_property
    def _parents(self) -> dict[ast.AST, ast.AST]:
        return {child: node for node in ast.walk(self.tree) for child in ast.iter_child_nodes(node)}

    @cached_property
    def _bindings(self) -> dict[ast.AST, dict[str, set[str]]]:
        """Per scope, what each name bound there may stand for, in any order.

        An import adds its target. Any other binding (a parameter, an assignment, a def, a loop or
        `with` target) adds the name with no target: a local, which is neither an import nor a
        builtin. `_STAR` holds the bases of `from x import *`.
        """
        bindings: dict[ast.AST, dict[str, set[str]]] = {}

        def bind(node: ast.AST, name: str, target: str | None = None) -> None:
            targets = bindings.setdefault(self._binding_scope(node, name), {}).setdefault(
                name, set()
            )
            if target is not None:
                targets.add(target)

        for node in ast.walk(self.tree):
            if isinstance(node, ast.Import | ast.ImportFrom):
                for name, target in self._imported(node):
                    bind(node, name, target)
            elif isinstance(node, _FUNCTIONS):
                for arg in _parameters(node.args):
                    bindings.setdefault(node, {}).setdefault(arg.arg, set())
                if not isinstance(node, ast.Lambda):
                    bind(node, node.name)
            elif isinstance(node, ast.ClassDef):
                bind(node, node.name)
            elif isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load):
                bind(node, node.id)
            elif isinstance(node, ast.ExceptHandler | ast.MatchAs | ast.MatchStar) and node.name:
                bind(node, node.name)
            elif isinstance(node, ast.MatchMapping) and node.rest:
                bind(node, node.rest)
        return bindings

    @cached_property
    def _declared(self) -> dict[ast.AST, dict[str, type[ast.Global | ast.Nonlocal]]]:
        """Per function, the names its `global` and `nonlocal` statements bind elsewhere."""
        declared: dict[ast.AST, dict[str, type[ast.Global | ast.Nonlocal]]] = {}
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Global | ast.Nonlocal):
                scope = declared.setdefault(self._scopes(node)[0], {})
                scope.update(dict.fromkeys(node.names, type(node)))
        return declared

    def _binding_scope(self, node: ast.AST, name: str) -> ast.AST:
        """The scope a binding of `name` at `node` lands in, after `global` and `nonlocal`."""
        scopes = self._scopes(node)
        if isinstance(self._parents.get(node), ast.NamedExpr):
            # A walrus in a comprehension binds in the scope around it.
            scopes = [s for s in scopes if not isinstance(s, _COMPREHENSIONS)]
        declaration = self._declared.get(scopes[0], {}).get(name)
        if declaration is ast.Global:
            return self.tree
        if declaration is ast.Nonlocal:
            return next((s for s in scopes[1:] if isinstance(s, _FUNCTIONS)), self.tree)
        return scopes[0]

    def _imported(self, node: ast.Import | ast.ImportFrom) -> Iterable[tuple[str, str]]:
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.asname:
                    yield alias.asname, alias.name
                else:  # `import os.path` binds `os`
                    top = alias.name.split(".")[0]
                    yield top, top
            return
        base = self._import_base(node)
        if base is None:
            return
        for alias in node.names:
            if alias.name == "*":
                yield _STAR, base
            else:
                yield alias.asname or alias.name, f"{base}.{alias.name}" if base else alias.name

    def _import_base(self, node: ast.ImportFrom) -> str | None:
        if not node.level:
            return node.module or ""
        package = self.module.split(".")
        if self.path.name != "__init__.py":
            package = package[:-1]
        if node.level - 1 >= len(package):
            return None  # beyond the top-level package: Python refuses it too
        parts = package[: len(package) - (node.level - 1)]
        return ".".join([*parts, node.module] if node.module else parts)

    def _scopes(self, node: ast.AST) -> list[ast.AST]:
        """The scopes `node` is evaluated in, innermost first.

        A function's decorators, defaults and annotations run in the enclosing scope, not its own;
        so does a comprehension's first iterable.
        """
        scopes: list[ast.AST] = []
        grandchild: ast.AST | None = None
        child = node
        parent = self._parents.get(child)
        while parent is not None:
            if isinstance(parent, _SCOPES):
                body = parent.body if isinstance(parent.body, list) else [parent.body]
                if any(child is statement for statement in body):
                    scopes.append(parent)
            elif isinstance(parent, _COMPREHENSIONS):
                outer = parent.generators[0]
                if not (child is outer and grandchild is outer.iter):
                    scopes.append(parent)
            grandchild, child, parent = child, parent, self._parents.get(parent)
        scopes.append(self.tree)
        return scopes

    def qualified_names(self, node: ast.expr, *, bound_stars: bool = True) -> frozenset[str]:
        """What a Name or Attribute chain names: after `import os as o`, `o.environ` is os.environ.

        A name bound nowhere stands for itself, so a builtin is itself (`print`). Several imports
        of one name in one scope give every candidate, and `from x import *` adds `x.name`. A local
        that isn't an import, or a call or subscript in the chain, gives nothing. With
        `bound_stars` false, a name some scope binds takes nothing from a star import.
        """
        if isinstance(node, ast.Attribute):
            bases = self.qualified_names(node.value, bound_stars=bound_stars)
            return frozenset(f"{base}.{node.attr}" for base in bases)
        if not isinstance(node, ast.Name):
            return frozenset()
        stars: set[str] = set()
        for depth, scope in enumerate(self._scopes(node)):
            # A class body's names aren't visible to the functions inside it.
            if depth and isinstance(scope, ast.ClassDef):
                continue
            names = self._bindings.get(scope, {})
            stars |= {f"{base}.{node.id}" if base else node.id for base in names.get(_STAR, ())}
            if node.id in names:
                return frozenset(names[node.id] | (stars if bound_stars else set()))
        return frozenset({node.id} | stars)

    def is_local(self, node: ast.expr) -> bool:
        """Whether the name a chain starts with is bound below module level: a function's or
        class's own, so the module's namespace says nothing of it."""
        while isinstance(node, ast.Attribute):
            node = node.value
        if not isinstance(node, ast.Name):
            return False
        for depth, scope in enumerate(self._scopes(node)):
            if depth and isinstance(scope, ast.ClassDef):
                continue
            if node.id in self._bindings.get(scope, {}):
                return scope is not self.tree
        return False

    def string_arguments(
        self, node: ast.AST, functions: frozenset[str], position: int, keyword: str | None = None
    ) -> list[str]:
        """The literals a call of one of `functions` is given at `position` or as `keyword`."""
        if not isinstance(node, ast.Call) or not self.qualified_names(node.func) & functions:
            return []
        arguments = node.args[position : position + 1]
        arguments += [k.value for k in node.keywords if keyword and k.arg == keyword]
        return [
            a.value for a in arguments if isinstance(a, ast.Constant) and isinstance(a.value, str)
        ]

    def imported(self, node: ast.AST) -> list[str]:
        """The absolute names `node` imports: `from a import b` gives `a.b`, `b` a module or not.

        A relative statement is resolved against this module. An `import_module` or `__import__`
        call counts only with a literal, absolute name, and `__import__` only with no level or a
        literal 0: any other level makes the name relative, or unknown.
        """
        if isinstance(node, ast.Import):
            return [alias.name for alias in node.names]
        if isinstance(node, ast.ImportFrom):
            base = self._import_base(node)
            if base is None:
                return []
            return [base if a.name == "*" else f"{base}.{a.name}" for a in node.names]
        names = self.string_arguments(node, _IMPORT_CALLS, 0, "name")
        if names and not self._absolute_level(node):
            return []
        return [name for name in names if name and not name.startswith(".")]

    def _absolute_level(self, node: ast.AST) -> bool:
        """Whether a call, if an `__import__`, has no level or a literal 0 (False too)."""
        if not isinstance(node, ast.Call) or not self.qualified_names(node.func) & _DUNDER_IMPORTS:
            return True
        levels = node.args[_LEVEL : _LEVEL + 1] + [
            k.value for k in node.keywords if k.arg == "level"
        ]
        return all(
            isinstance(level, ast.Constant) and isinstance(level.value, int) and level.value == 0
            for level in levels
        )

    def in_class_body(self, node: ast.AST) -> bool:
        """Whether a def sits in a class body itself, under `if` or `try` too: a method."""
        parent = self._parents.get(node)
        while parent is not None and not isinstance(parent, _SCOPES):
            parent = self._parents.get(parent)
        return isinstance(parent, ast.ClassDef)

    def enclosing_class(self, node: ast.AST) -> ast.ClassDef | None:
        """The innermost class `node` is inside, through any functions between."""
        parent = self._parents.get(node)
        while parent is not None and not isinstance(parent, ast.ClassDef):
            parent = self._parents.get(parent)
        return parent

    def in_type_checking(self, node: ast.AST) -> bool:
        """Whether `node` is in the body of an `if TYPE_CHECKING:` (typing's, not a local flag)."""
        child = node
        parent = self._parents.get(child)
        while parent is not None:
            if isinstance(parent, ast.If) and any(child is s for s in parent.body):
                names = self.qualified_names(parent.test)
                if names and names <= _TYPE_CHECKING:
                    return True
            child, parent = parent, self._parents.get(parent)
        return False


def _parameters(args: ast.arguments) -> list[ast.arg]:
    extra = [a for a in (args.vararg, args.kwarg) if a is not None]
    return [*args.posonlyargs, *args.args, *args.kwonlyargs, *extra]


def list_sources(package_dir: Path, package: str, exclude: Iterable[str] = ()) -> list[SourceFile]:
    """Every `.py` file under `package_dir`, parsed, leaving out the suite subpackages in `exclude`.

    Not `pkgutil`, which misses a directory without `__init__.py`. `__main__.py` is in, and
    directory symlinks are followed.
    """
    prefix = f"{package}."
    excluded = [
        package_dir.joinpath(*name.removeprefix(prefix).split("."))
        if name != package
        else package_dir
        for name in exclude
        if name == package or name.startswith(prefix)
    ]
    paths = sorted(_python_files(package_dir), key=lambda p: p.relative_to(package_dir).parts)
    sources = []
    for path in paths:
        if any(path.is_relative_to(directory) for directory in excluded):
            continue
        parts = path.relative_to(package_dir).with_suffix("").parts
        if parts[-1] == "__init__":
            parts = parts[:-1]
        sources.append(SourceFile(path=path, module=".".join((package, *parts)), tree=_parse(path)))
    if not sources:
        raise SourceError(f"{package}: no Python source under {package_dir}")
    return sources


def project_sources(project: Project) -> list[SourceFile]:
    """The claimant's source, as clauses 4 to 8 bind it: without the suites it publishes."""
    spec = importlib.util.find_spec(project.package)  # found, not imported
    if spec is None or spec.origin is None:
        raise SourceError(f"{project.package}: no installed package")
    return list_sources(Path(spec.origin).parent, project.package, project.suite_packages)


def _python_files(package_dir: Path) -> list[Path]:
    """Every `.py` file, through directory symlinks, each real directory once (a link may loop)."""
    files: list[Path] = []
    seen: set[Path] = set()
    pending = [package_dir]
    while pending:
        directory = pending.pop()
        real = directory.resolve()
        if real in seen:
            continue
        seen.add(real)
        try:
            entries = list(os.scandir(directory))
        except OSError as error:
            raise SourceError(f"{directory}: unreadable source: {error}") from error
        for entry in entries:
            path = directory / entry.name
            if entry.is_dir():  # follows symlinks
                pending.append(path)
            elif entry.name.endswith(".py") and entry.is_file():
                files.append(path)
    return files


def _parse(path: Path) -> ast.Module:
    try:
        source = path.read_bytes()
    except OSError as error:
        raise SourceError(f"{path}: unreadable source: {error}") from error
    try:
        return ast.parse(source, filename=str(path))  # bytes: the coding cookie applies
    except (SyntaxError, ValueError, RecursionError, MemoryError) as error:
        raise SourceError(f"{path}: not valid Python: {error}") from error


@dataclass(frozen=True)
class SetupFunction:
    """A setup function from the manifest: the function, and its `def` in the package's source."""

    reference: str
    function: FunctionType
    source: SourceFile
    node: FunctionNode

    @cached_property
    def _body(self) -> frozenset[ast.AST]:
        return frozenset(n for statement in self.node.body for n in ast.walk(statement))

    def covers(self, node: ast.AST) -> bool:
        """Whether `node` is exempt: in the body only, as decorators and defaults run at import."""
        return node in self._body


def resolve_setup(reference: str, sources: Sequence[SourceFile]) -> SetupFunction:
    """Resolve `package.module:Class.method` to its function and its `def` among `sources`.

    Imports the named module, never a `__main__`.
    """
    module_name, _, qualname = reference.partition(":")
    if not module_name or not qualname:
        raise SourceError(f"{reference!r}: a setup function is named package.module:qualified.name")
    if "__main__" in module_name.split("."):
        raise SourceError(
            f"{reference!r}: __main__ is read, never imported, so it has no setup function"
        )
    try:
        obj: object = importlib.import_module(module_name)
    except KeyboardInterrupt:
        raise
    except BaseException as error:  # sys.exit or a skip on import would otherwise look like a pass
        raise SourceError(
            f"{reference!r}: cannot import {module_name}: {describe(error)}"
        ) from error
    owner = module_name
    for part in qualname.split("."):
        try:
            # Static on a class, so a classmethod or property comes back as itself, not its result.
            obj = inspect.getattr_static(obj, part) if inspect.isclass(obj) else getattr(obj, part)
            obj = _unwrap(obj, reference)
        except (KeyboardInterrupt, SourceError):
            raise
        except AttributeError:
            raise SourceError(f"{reference!r}: {owner} has no attribute {part!r}") from None
        except BaseException as error:  # the claimant's __getattr__ may exit or skip
            raise SourceError(
                f"{reference!r}: looking up {part!r} on {owner} raised {describe(error)}"
            ) from error
        owner = f"{owner}.{part}"
    # type(), not isinstance, which runs a __class__ property; FunctionType has no subclass.
    if type(obj) is not FunctionType:
        raise SourceError(f"{reference!r}: not a function but {type_name(type(obj))}")
    if obj.__code__.co_name == "<lambda>":
        raise SourceError(f"{reference!r}: a lambda has no body to exempt; use def")
    source, node = _find_def(reference, obj, sources)
    _check_not_hidden(reference, module_name, qualname, node, sources)
    return SetupFunction(reference, obj, source, node)


def _unwrap(obj: object, reference: str) -> object:
    """Through classmethod, staticmethod, property, bound methods and `functools.wraps`."""
    for _ in range(_MAX_UNWRAP):
        if isinstance(obj, classmethod | staticmethod | MethodType):
            obj = obj.__func__
        elif isinstance(obj, property) and obj.fget is not None:
            obj = obj.fget
        else:
            try:
                unwrapped = inspect.unwrap(obj)  # type: ignore[arg-type]  # any object; returns it if unwrapped
            except ValueError as error:  # a __wrapped__ cycle
                raise SourceError(f"{reference!r}: {error}") from error
            if unwrapped is obj:
                return obj
            obj = unwrapped
    raise SourceError(f"{reference!r}: more than {_MAX_UNWRAP} wrappers")


def _check_not_hidden(
    reference: str, module: str, qualname: str, found: FunctionNode, sources: Sequence[SourceFile]
) -> None:
    """Refuse a function that is none of the defs the reference names.

    A decorator without `functools.wraps` leaves its wrapper where the def was, and exempting the
    wrapper's body would exempt the wrong code. Several defs may share the name (a property's
    setter, the branches of an `if` or `try`): any of them will do. A re-export names no def of
    its own, so it passes.
    """
    source = next((s for s in sources if s.module == module), None)
    if source is None:
        return
    named = _defs_at(source.tree.body, qualname.split("."))
    if named and found not in named:
        raise SourceError(
            f"{reference!r}: the def at {source.path}:{named[-1].lineno} is hidden by a decorator"
            " without functools.wraps"
        )


def _defs_at(body: list[ast.stmt], parts: list[str]) -> list[FunctionNode | ast.ClassDef]:
    """Every def or class named `parts[0]` among `body`'s statements, then down `parts[1:]`.

    None where the name is also imported there: the import may be what answers to it, as in
    `try: from .fast import f` with a fallback def.
    """
    found: list[FunctionNode | ast.ClassDef] = []
    pending: list[ast.AST] = list(body)
    while pending:
        node = pending.pop(0)
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            if node.name == parts[0]:
                found.append(node)
        elif isinstance(node, ast.Import | ast.ImportFrom):
            if any((alias.asname or alias.name) == parts[0] for alias in node.names):
                return []
        else:  # a def under `if`, `try`, `except` or `case` is still at this level
            pending += [
                child
                for child in ast.iter_child_nodes(node)
                if isinstance(child, ast.stmt | ast.excepthandler | ast.match_case)
            ]
    if len(parts) == 1:
        return found
    classes = [node for node in found if isinstance(node, ast.ClassDef)]
    return [d for node in classes for d in _defs_at(node.body, parts[1:])]


def setup_functions(
    references: Iterable[str], sources: Sequence[SourceFile]
) -> list[SetupFunction]:
    """The setup entries that resolve. One that doesn't exempts nothing, and clause 1 reports it."""
    found = []
    for reference in references:
        try:
            found.append(resolve_setup(reference, sources))
        except SourceError:
            continue
    return found


def exempt(node: ast.AST, setup: Iterable[SetupFunction]) -> bool:
    """Whether `node` is in the body of a setup function."""
    return any(function.covers(node) for function in setup)


def _find_def(
    reference: str, function: FunctionType, sources: Sequence[SourceFile]
) -> tuple[SourceFile, FunctionNode]:
    code = function.__code__
    path = Path(code.co_filename).resolve()
    source = next((s for s in sources if s.path.resolve() == path), None)
    if source is None:
        raise SourceError(f"{reference!r}: defined outside the package's source, in {path}")
    node = _def_at(source, code.co_name, code.co_firstlineno)
    if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
        raise SourceError(f"{reference!r}: no def {code.co_name} at {path}:{code.co_firstlineno}")
    return source, node


def locate_function(
    function: FunctionType, sources: Sequence[SourceFile]
) -> tuple[SourceFile, FunctionNode] | None:
    """The `def` of `function` among `sources`, or None: defined elsewhere, or a lambda."""
    try:
        return _find_def("", function, sources)
    except SourceError:
        return None


def locate_class(
    module: str, name: str, first_line: int, sources: Sequence[SourceFile]
) -> ast.ClassDef | None:
    """The `class` statement of `module` named `name` whose first line, decorators included, is
    `first_line` (a class's `__firstlineno__`), or None."""
    source = next((s for s in sources if s.module == module), None)
    if source is None:
        return None
    node = _def_at(source, name, first_line)
    return node if isinstance(node, ast.ClassDef) else None


def _def_at(source: SourceFile, name: str, first_line: int) -> FunctionNode | ast.ClassDef | None:
    for node in ast.walk(source.tree):
        # A code object's or class's first line is its first decorator's, not the def's.
        if (
            isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef)
            and node.name == name
            and min([node.lineno, *(d.lineno for d in node.decorator_list)]) == first_line
        ):
            return node
    return None
