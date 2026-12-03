"""The source model charter-v1's checks share: files, aliases, TYPE_CHECKING, setup functions.

Source is read and parsed, never imported, so `__main__.py` is checked without running it (0002,
decision 18). Only resolving a setup function imports, and only the module the manifest names.
"""

import ast
import importlib
import inspect
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from types import FunctionType, MethodType

from charter._errors import InvalidError

type FunctionNode = ast.FunctionDef | ast.AsyncFunctionDef

_SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)
_TYPE_CHECKING = frozenset({"typing.TYPE_CHECKING", "typing_extensions.TYPE_CHECKING"})
# Enough for any real stack of decorators; a bound stops a pathological __wrapped__ chain.
_MAX_UNWRAP = 100


class SourceError(InvalidError):
    """The package's source, or a setup function the manifest names, can't be read."""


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
        """Per scope, what each imported (or parameter) name may stand for, in any order."""
        bindings: dict[ast.AST, dict[str, set[str]]] = {}
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Import | ast.ImportFrom):
                scope = bindings.setdefault(self._scopes(node)[0], {})
                for name, target in self._imported(node):
                    scope.setdefault(name, set()).add(target)
            elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda):
                # A parameter shadows a module-level import of the same name.
                scope = bindings.setdefault(node, {})
                for arg in _parameters(node.args):
                    scope.setdefault(arg.arg, set()).add(arg.arg)
        return bindings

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
            if alias.name != "*":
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

        A function's decorators, defaults and annotations run in the enclosing scope, not its own.
        """
        scopes: list[ast.AST] = []
        child = node
        parent = self._parents.get(child)
        while parent is not None:
            if isinstance(parent, _SCOPES):
                body = parent.body if isinstance(parent.body, list) else [parent.body]
                if any(child is statement for statement in body):
                    scopes.append(parent)
            child, parent = parent, self._parents.get(parent)
        scopes.append(self.tree)
        return scopes

    def qualified_names(self, node: ast.expr) -> frozenset[str]:
        """What a Name or Attribute chain names: after `import os as o`, `o.environ` is os.environ.

        A name that isn't imported stands for itself (`print`). Several imports of one name in one
        scope give every candidate. A call or subscript in the chain gives nothing.
        """
        if isinstance(node, ast.Attribute):
            return frozenset(f"{base}.{node.attr}" for base in self.qualified_names(node.value))
        if not isinstance(node, ast.Name):
            return frozenset()
        for depth, scope in enumerate(self._scopes(node)):
            # A class body's names aren't visible to the functions inside it.
            if depth and isinstance(scope, ast.ClassDef):
                continue
            targets = self._bindings.get(scope, {}).get(node.id)
            if targets:
                return frozenset(targets)
        return frozenset({node.id})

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

    `rglob`, not `pkgutil`, which misses a directory without `__init__.py`. `__main__.py` is in.
    """
    prefix = f"{package}."
    excluded = [
        package_dir.joinpath(*name.removeprefix(prefix).split("."))
        if name != package
        else package_dir
        for name in exclude
        if name == package or name.startswith(prefix)
    ]
    paths = sorted(
        (p for p in package_dir.rglob("*.py") if p.is_file()),
        key=lambda p: p.relative_to(package_dir).parts,
    )
    sources = []
    for path in paths:
        if any(path.is_relative_to(directory) for directory in excluded):
            continue
        parts = path.relative_to(package_dir).with_suffix("").parts
        if parts[-1] == "__init__":
            parts = parts[:-1]
        tree = ast.parse(path.read_bytes(), filename=str(path))  # bytes: the coding cookie applies
        sources.append(SourceFile(path=path, module=".".join((package, *parts)), tree=tree))
    if not sources:
        raise SourceError(f"{package}: no Python source under {package_dir}")
    return sources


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
        raise SourceError(f"{reference!r}: cannot import {module_name}: {error!r}") from error
    owner = module_name
    for part in qualname.split("."):
        try:
            # Static on a class, so a classmethod or property comes back as itself, not its result.
            obj = inspect.getattr_static(obj, part) if inspect.isclass(obj) else getattr(obj, part)
        except AttributeError:
            raise SourceError(f"{reference!r}: {owner} has no attribute {part!r}") from None
        obj = _unwrap(obj, reference)
        owner = f"{owner}.{part}"
    if not isinstance(obj, FunctionType):
        raise SourceError(f"{reference!r}: not a function but {type(obj).__name__}")
    if obj.__code__.co_name == "<lambda>":
        raise SourceError(f"{reference!r}: a lambda has no body to exempt; use def")
    return SetupFunction(reference, obj, *_find_def(reference, obj, sources))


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


def _find_def(
    reference: str, function: FunctionType, sources: Sequence[SourceFile]
) -> tuple[SourceFile, FunctionNode]:
    code = function.__code__
    path = Path(code.co_filename).resolve()
    source = next((s for s in sources if s.path.resolve() == path), None)
    if source is None:
        raise SourceError(f"{reference!r}: defined outside the package's source, in {path}")
    for node in ast.walk(source.tree):
        # co_firstlineno is the first decorator's line, not the def's.
        if (
            isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
            and node.name == code.co_name
            and min([node.lineno, *(d.lineno for d in node.decorator_list)]) == code.co_firstlineno
        ):
            return source, node
    raise SourceError(f"{reference!r}: no def {code.co_name} at {path}:{code.co_firstlineno}")
