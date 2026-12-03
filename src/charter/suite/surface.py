"""Clause 2's snapshot: the surface, rendered from source, and the command that writes it.

`python -m charter.suite.surface`, run in the project, writes `charter-surface.json` at its root,
which the project commits; clause 2's check fails when the surface no longer matches it.

Each name in `__all__` maps to an entry. A function is its `def` line, decorators included; a class
is its `class` line, its public attributes (assigned or annotated in its body, in order) and its
public and dunder methods (decorators included, each name's defs in order). Both are read from the
package's source with `ast.unparse`, never `inspect.signature`, so the file is the same on every
Python version this kit supports. Anything else, and a function or class defined outside the
package's source, is its kind only.
"""

import argparse
import ast
import importlib
import inspect
import json
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from types import FunctionType, ModuleType
from typing import cast

from charter._cli import (
    EXIT_CODES,
    INTERRUPTED,
    USAGE,
    _Parser,
    _report,
    _same_directory,
    _say,
    _UsageError,
)
from charter._discovery import find_project
from charter._errors import CharterError
from charter._manifest import find_root
from charter.suite._source import (
    Finding,
    FunctionNode,
    SourceFile,
    describe,
    locate_class,
    locate_function,
    project_sources,
    type_name,
)

SNAPSHOT = "charter-surface.json"
COMMAND = "python -m charter.suite.surface"

type Entry = dict[str, object]
type Surface = dict[str, Entry]


@dataclass(frozen=True)
class Exports:
    """What `__all__` lists, and what is wrong with it."""

    where: tuple[Path, int]
    objects: Mapping[str, object]
    problems: tuple[Finding, ...]


def exports(subject: ModuleType, package: str, sources: Sequence[SourceFile]) -> Exports:
    """`__all__`'s names, the object each resolves to, and every problem with it.

    Exactly a list or tuple of exact strings, so that reading it runs none of the claimant's code;
    looking up each name may (a module `__getattr__`), and nothing it raises escapes.
    """
    where = _all_line(package, sources)
    try:
        declared = subject.__all__
    except KeyboardInterrupt:
        raise
    except AttributeError:
        return Exports(where, {}, (Finding(*where, 2, "no `__all__`: list the public names"),))
    except BaseException as error:
        problem = f"reading `__all__` raised {describe(error)}"
        return Exports(where, {}, (Finding(*where, 2, problem),))
    # By identity: `in` would compare with a metaclass's __eq__.
    if type(declared) is not list and type(declared) is not tuple:
        problem = f"`__all__` is a {type_name(type(declared))}, not a list or tuple of names"
        return Exports(where, {}, (Finding(*where, 2, problem),))
    problems: list[Finding] = []
    names: list[str] = []
    objects: dict[str, object] = {}
    for item in declared:
        if type(item) is not str:
            kind = type_name(type(item))
            problems.append(Finding(*where, 2, f"`__all__` holds a {kind}, not a str"))
        elif item in names:
            problems.append(Finding(*where, 2, f"`__all__` lists {item!r} more than once"))
        else:
            names.append(item)
    for name in names:
        try:
            objects[name] = getattr(subject, name)
        except KeyboardInterrupt:
            raise
        except AttributeError:
            problems.append(Finding(*where, 2, f"`__all__` lists {name!r}, which {package} lacks"))
        except BaseException as error:
            problem = f"`__all__` lists {name!r}: looking it up raised {describe(error)}"
            problems.append(Finding(*where, 2, problem))
    return Exports(where, objects, tuple(problems))


def _all_line(package: str, sources: Sequence[SourceFile]) -> tuple[Path, int]:
    """The package's `__init__.py`, and the line that first binds `__all__` there (else 1)."""
    init = next((s for s in sources if s.module == package), sources[0])
    lines = [
        node.lineno
        for node in ast.walk(init.tree)
        if isinstance(node, ast.Assign | ast.AnnAssign | ast.AugAssign)
        for target in (node.targets if isinstance(node, ast.Assign) else [node.target])
        if isinstance(target, ast.Name) and target.id == "__all__"
    ]
    return init.path, min(lines, default=1)


def surface(found: Exports, sources: Sequence[SourceFile]) -> tuple[Surface, list[Finding]]:
    """Each exported name's entry, and a problem for each object that couldn't be read."""
    entries: Surface = {}
    problems: list[Finding] = []
    for name, obj in found.objects.items():
        try:
            entries[name] = entry(obj, sources)
        except KeyboardInterrupt:
            raise
        except BaseException as error:  # a __class__, __wrapped__ or metaclass of its own
            problem = f"`{name}`: reading what it is raised {describe(error)}"
            problems.append(Finding(*found.where, 2, problem))
    return entries, problems


def entry(obj: object, sources: Sequence[SourceFile]) -> Entry:
    """One name's entry. It may run the claimant's code: the caller catches what it raises."""
    if issubclass(type(obj), type):  # not isinstance: a __class__ of its own would answer
        cls = cast(type, obj)
        first_line = vars(cls).get("__firstlineno__")
        node = None
        if isinstance(first_line, int):
            node = locate_class(cls.__module__, cls.__name__, first_line, sources)
        return {"kind": "class"} if node is None else _class(node)
    function = inspect.unwrap(obj) if callable(obj) else obj
    if isinstance(function, FunctionType):
        located = locate_function(function, sources)
        return {"kind": "function"} if located is None else _function(located[1])
    return {"kind": type(obj).__qualname__}


def _function(node: FunctionNode) -> Entry:
    return {"kind": "function", "def": _def(node)}


def _def(node: FunctionNode) -> str:
    keyword = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
    returns = f" -> {ast.unparse(node.returns)}" if node.returns else ""
    line = f"{keyword} {node.name}{_type_params(node)}({ast.unparse(node.args)}){returns}"
    return _decorated(node, line)


def _class(node: ast.ClassDef) -> Entry:
    bases = [ast.unparse(base) for base in [*node.bases, *node.keywords]]
    line = f"class {node.name}{_type_params(node)}" + (f"({', '.join(bases)})" if bases else "")
    attributes: list[str] = []
    methods: dict[str, list[str]] = {}
    for statement in _members(node.body):
        if isinstance(statement, ast.FunctionDef | ast.AsyncFunctionDef):
            if _public(statement.name, dunder=True):
                methods.setdefault(statement.name, []).append(_def(statement))
        elif isinstance(statement, ast.AnnAssign):
            target = statement.target
            if isinstance(target, ast.Name) and _public(target.id):
                attributes.append(ast.unparse(statement))
        elif isinstance(statement, ast.Assign):
            value = ast.unparse(statement.value)
            attributes += [
                f"{target.id} = {value}"
                for target in statement.targets
                if isinstance(target, ast.Name) and _public(target.id)
            ]
    return {
        "kind": "class",
        "def": _decorated(node, line),
        "attributes": attributes,
        "methods": methods,
    }


def _members(body: list[ast.stmt]) -> list[ast.stmt]:
    """A class body's statements, and those under an `if`, `try`, `with` or `match` in it."""
    found: list[ast.stmt] = []
    pending: list[ast.AST] = list(body)
    while pending:
        node = pending.pop(0)
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.Assign | ast.AnnAssign):
            found.append(node)
        elif not isinstance(node, ast.ClassDef):  # a nested class is not rendered
            children = [
                child
                for child in ast.iter_child_nodes(node)
                if isinstance(child, ast.stmt | ast.excepthandler | ast.match_case)
            ]
            pending[:0] = children
    return found


def _public(name: str, *, dunder: bool = False) -> bool:
    if dunder and name.startswith("__") and name.endswith("__"):
        return True
    return not name.startswith("_")


def _type_params(node: FunctionNode | ast.ClassDef) -> str:
    params = [ast.unparse(param) for param in node.type_params]
    return f"[{', '.join(params)}]" if params else ""


def _decorated(node: FunctionNode | ast.ClassDef, line: str) -> str:
    return " ".join([*(f"@{ast.unparse(d)}" for d in node.decorator_list), line])


def dumps(entries: Surface) -> str:
    """The file's text: sorted keys, two-space indent, ASCII only, one final newline."""
    return json.dumps(entries, indent=2, sort_keys=True, ensure_ascii=True) + "\n"


def differences(snapshot: object, current: Surface) -> list[str]:
    """How the current surface differs from the snapshot's, one line per name or member."""
    if not isinstance(snapshot, dict):
        return [f"the snapshot is a JSON {type(snapshot).__name__}, not an object of names"]
    lines: list[str] = []
    for name in sorted(snapshot.keys() | current.keys()):
        if name not in current:
            lines.append(f"`{name}` is in the snapshot but not exported")
        elif name not in snapshot:
            lines.append(f"`{name}` is exported but not in the snapshot")
        else:
            lines += _changed(name, snapshot[name], current[name])
    return lines


def _changed(where: str, old: object, new: object) -> list[str]:
    if isinstance(old, dict) and isinstance(new, dict):
        lines: list[str] = []
        for key in sorted(old.keys() | new.keys()):
            if key not in new:
                lines.append(f"`{where}`: {key} is in the snapshot only")
            elif key not in old:
                lines.append(f"`{where}`: {key} is in the source only")
            else:
                lines += _changed(f"{where}.{key}", old[key], new[key])
        return lines
    if old == new:
        return []
    return [f"`{where}`: the snapshot has {json.dumps(old)}, the source {json.dumps(new)}"]


def read_snapshot(root: Path) -> tuple[object, Finding | None]:
    """The committed snapshot, parsed, or a finding saying why there is none to compare."""
    path = root / SNAPSHOT
    try:
        return json.loads(path.read_bytes()), None
    except FileNotFoundError:
        why = f"no snapshot of the surface: write it with `{COMMAND}`, then commit it"
    except OSError as error:
        why = f"the snapshot cannot be read: {error.strerror or error}"
    except (ValueError, RecursionError) as error:  # UnicodeDecodeError is a ValueError
        why = f"the snapshot is not JSON: {error}"
    return None, Finding(path, 1, 2, why)


def main(argv: Sequence[str] | None = None) -> int:
    """Write the snapshot for the project around the working directory."""
    try:
        _parser().parse_args(argv)
    except _UsageError as error:
        _report(f"command line: {error}", f"run: {COMMAND} --help")
        return USAGE
    except SystemExit as done:  # --help, already printed to stdout
        return done.code if isinstance(done.code, int) else 0
    try:
        return _write(Path.cwd())
    except KeyboardInterrupt:
        _report("charter: interrupted", None)
        return INTERRUPTED
    except CharterError as error:
        _report(str(error), error.hint)
        return EXIT_CODES.get(error.category, 1)
    except BaseException as error:  # a SystemExit(0) from the package included: never a write
        _report(f"surface: unexpected {describe(error)}", None)
        return 1


def _parser() -> argparse.ArgumentParser:
    return _Parser(
        prog=COMMAND,
        description=(
            f"Write {SNAPSHOT} at the project root: the exported names and signatures that "
            "charter-v1's clause 2 compares the package with. Commit the file."
        ),
    )


def _write(cwd: Path) -> int:
    root = find_root(cwd)
    saved = list(sys.path)
    # As the runner does, so the package found is the one the suite will check.
    sys.path[:] = [entry for entry in sys.path if not _same_directory(entry, cwd)]
    if str(root) not in sys.path:
        sys.path.append(str(root))
    try:
        project = find_project(root)
        sources = project_sources(project)
        try:
            subject = importlib.import_module(project.package)
        except KeyboardInterrupt:
            raise
        except BaseException as error:
            why = f"subject: importing {project.package}: {describe(error)}"
            raise CharterError(why) from error
        found = exports(subject, project.package, sources)
        entries, problems = surface(found, sources)
    finally:
        sys.path[:] = saved
    if found.problems or problems:
        for problem in [*found.problems, *problems]:
            _report(f"surface: {problem}", None)
        _report(f"surface: {SNAPSHOT} not written", "fix __all__, then run this again")
        return 1
    (root / SNAPSHOT).write_bytes(dumps(entries).encode("ascii"))
    _say(f"charter: wrote {SNAPSHOT}: {len(entries)} exported names")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
