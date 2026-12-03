"""The suite's source model: listing, import aliases, TYPE_CHECKING and setup functions."""

import ast
import itertools
import sys
import textwrap
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from charter.suite._source import (
    Finding,
    SetupFunction,
    SourceError,
    SourceFile,
    list_sources,
    resolve_setup,
)

_names = itertools.count()

Make = Callable[[dict[str, str]], tuple[str, Path]]


@pytest.fixture
def make_package(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Make]:
    """Write a package under a fresh name on sys.path; its modules are forgotten afterwards."""
    monkeypatch.syspath_prepend(str(tmp_path))
    made: list[str] = []

    def make(files: dict[str, str]) -> tuple[str, Path]:
        name = f"charter_fake_{next(_names)}"
        made.append(name)
        root = tmp_path / name
        for relative, text in files.items():
            path = root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(textwrap.dedent(text))
        return name, root

    yield make
    for module in [m for m in sys.modules if m.split(".")[0] in made]:
        del sys.modules[module]


def parse(text: str, module: str = "pkg.mod", path: Path = Path("pkg/mod.py")) -> SourceFile:
    return SourceFile(path=path, module=module, tree=ast.parse(textwrap.dedent(text)))


def first[T: ast.AST](source: SourceFile, kind: type[T]) -> T:
    return next(node for node in ast.walk(source.tree) if isinstance(node, kind))


def expressions(source: SourceFile) -> list[ast.expr]:
    """Every Name and Attribute, breadth first: an outer chain before its parts."""
    return [n for n in ast.walk(source.tree) if isinstance(n, ast.Attribute | ast.Name)]


# Finding


def test_a_finding_formats_as_path_line_clause_message() -> None:
    finding = Finding(Path("src/pkg/mod.py"), 12, 4, "reads os.environ")
    assert str(finding) == "src/pkg/mod.py:12: clause 4: reads os.environ"


# Listing


def test_listing_finds_every_py_file_including_dirs_without_init_and_main(
    make_package: Make,
) -> None:
    name, root = make_package(
        {
            "__init__.py": "",
            "__main__.py": "raise SystemExit(1)\n",
            "a.py": "",
            "plain/b.py": "",  # no __init__.py: pkgutil would miss it
            "plain/deeper/c.py": "",
            "notes.txt": "",
        }
    )
    sources = list_sources(root, name)
    assert [s.module for s in sources] == [
        name,
        f"{name}.__main__",
        f"{name}.a",
        f"{name}.plain.b",
        f"{name}.plain.deeper.c",
    ]
    assert all(isinstance(s.tree, ast.Module) for s in sources)
    assert f"{name}.__main__" not in sys.modules, "__main__.py was imported, not read"


def test_listing_leaves_out_the_given_suite_subpackages(make_package: Make) -> None:
    name, root = make_package(
        {
            "__init__.py": "",
            "core.py": "",
            "suite/__init__.py": "",
            "suite/test_x.py": "",
            "suites.py": "",
        }
    )
    sources = list_sources(root, name, exclude=[f"{name}.suite", "other.suite"])
    assert [s.module for s in sources] == [name, f"{name}.core", f"{name}.suites"]


def test_a_package_with_no_source_is_an_error(tmp_path: Path) -> None:
    (tmp_path / "empty").mkdir()
    with pytest.raises(SourceError, match="no Python source"):
        list_sources(tmp_path / "empty", "empty")


def test_a_package_whose_only_source_is_its_suite_is_an_error(make_package: Make) -> None:
    name, root = make_package({"suite/test_x.py": ""})
    with pytest.raises(SourceError, match="no Python source"):
        list_sources(root, name, exclude=[f"{name}.suite"])


def test_listing_reads_the_source_encoding(make_package: Make) -> None:
    name, root = make_package({"__init__.py": ""})
    (root / "latin.py").write_bytes(b"# -*- coding: latin-1 -*-\nNAME = '\xe9'\n")
    sources = list_sources(root, name)
    assert any(s.module == f"{name}.latin" for s in sources)


# Import aliases


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("import os\nos.environ", "os.environ"),
        ("import os as o\no.environ", "os.environ"),
        ("from os import environ as e\ne", "os.environ"),
        ("from os import environ\nenviron.get", "os.environ.get"),
        ("import os.path\nos.path.join", "os.path.join"),
        ("import os.path as p\np.join", "os.path.join"),
        ("from logging import config\nconfig.dictConfig", "logging.config.dictConfig"),
        ("print", "print"),  # an unimported name resolves to itself
    ],
)
def test_names_and_attribute_chains_resolve_to_qualified_names(text: str, expected: str) -> None:
    source = parse(text)
    expression = source.tree.body[-1]
    assert isinstance(expression, ast.Expr)
    assert source.qualified_names(expression.value) == {expected}


def test_relative_imports_resolve_against_the_module() -> None:
    source = parse("from . import sibling\nfrom ..up import thing\nsibling.x\nthing", "a.b.mod")
    names = [source.qualified_names(e) for e in expressions(source)]
    assert {"a.b.sibling.x"} in names
    assert {"a.up.thing"} in names


def test_relative_imports_in_an_init_resolve_against_the_package() -> None:
    source = parse("from .core import run\nrun", "a.b", Path("a/b/__init__.py"))
    assert source.qualified_names(expressions(source)[0]) == {"a.b.core.run"}


def test_a_call_or_subscript_in_the_chain_does_not_resolve() -> None:
    source = parse("import os\nos.getenv('X').strip\n")
    outer = first(source, ast.Attribute)
    assert outer.attr == "strip"
    assert source.qualified_names(outer) == frozenset()


def test_an_import_inside_a_function_is_seen_only_there() -> None:
    source = parse(
        """
        def f():
            from os import environ as e
            return e

        def g():
            return e
        """
    )
    f, g = (n for n in source.tree.body if isinstance(n, ast.FunctionDef))
    in_f = next(n for n in ast.walk(f) if isinstance(n, ast.Name) and n.id == "e")
    in_g = next(n for n in ast.walk(g) if isinstance(n, ast.Name) and n.id == "e")
    assert source.qualified_names(in_f) == {"os.environ"}
    assert source.qualified_names(in_g) == {"e"}


def test_a_parameter_shadows_an_import_but_not_in_its_default() -> None:
    source = parse("from os import environ\ndef f(environ=environ):\n    return environ\n")
    default, inside = (
        n for n in ast.walk(source.tree) if isinstance(n, ast.Name) and n.id == "environ"
    )
    assert source.qualified_names(default) == {"os.environ"}
    assert source.qualified_names(inside) == {"environ"}


def test_a_name_bound_to_two_imports_resolves_to_both() -> None:
    source = parse("import os as e\nfrom x import y as e\ne.environ")
    assert source.qualified_names(expressions(source)[0]) == {"os.environ", "x.y.environ"}


def test_a_class_body_import_is_not_seen_by_its_methods() -> None:
    source = parse(
        """
        class C:
            import os as o
            here = o

            def m(self):
                return o
        """
    )
    here, there = (n for n in ast.walk(source.tree) if isinstance(n, ast.Name) and n.id == "o")
    assert source.qualified_names(here) == {"os"}
    assert source.qualified_names(there) == {"o"}


# TYPE_CHECKING


@pytest.mark.parametrize(
    "guard",
    [
        "from typing import TYPE_CHECKING\nif TYPE_CHECKING:",
        "import typing\nif typing.TYPE_CHECKING:",
        "import typing as t\nif t.TYPE_CHECKING:",
        "from typing_extensions import TYPE_CHECKING as TC\nif TC:",
    ],
)
def test_an_import_under_type_checking_is_marked(guard: str) -> None:
    source = parse(f"{guard}\n    import requests\nelse:\n    import json\nimport os\n")
    marked = {
        alias.name: source.in_type_checking(node)
        for node in ast.walk(source.tree)
        if isinstance(node, ast.Import)
        for alias in node.names
        if alias.name != "typing"
    }
    assert marked == {"requests": True, "json": False, "os": False}


@pytest.mark.parametrize(
    "guard",
    [
        "TYPE_CHECKING = True\nif TYPE_CHECKING:",  # its own flag, not typing's
        "from typing import TYPE_CHECKING\nif not TYPE_CHECKING:",
        "from typing import TYPE_CHECKING\nif TYPE_CHECKING or True:",
    ],
)
def test_other_guards_are_not_type_checking(guard: str) -> None:
    source = parse(f"{guard}\n    import requests\n")
    assert not source.in_type_checking(first(source, ast.Import))


# Setup functions


SETTINGS = """
    import functools
    import os


    def deco(function):
        @functools.wraps(function)
        def wrapper(*args, **kwargs):
            return function(*args, **kwargs)

        return wrapper


    def configure(level=os.environ.get("LEVEL")):
        return os.environ["A"]


    class Settings:
        @classmethod
        @deco
        def resolve(cls, environ=os.environ):
            return os.environ.get("B")

        @staticmethod
        def read_file(path):
            return path

        @property
        def value(self):
            return os.getenv("C")

        @deco
        def wrapped(self):
            return os.getenv("D")

        class Inner:
            def deep(self):
                return 1
"""


@pytest.fixture
def settings(make_package: Make) -> tuple[str, list[SourceFile]]:
    name, root = make_package({"__init__.py": "", "settings.py": SETTINGS})
    return name, list_sources(root, name)


def environs(setup: SetupFunction) -> list[ast.Attribute]:
    """Each `.environ` in the def, decorators and defaults included, in source order."""
    found = [
        n for n in ast.walk(setup.node) if isinstance(n, ast.Attribute) and n.attr == "environ"
    ]
    return sorted(found, key=lambda n: (n.lineno, n.col_offset))


@pytest.mark.parametrize(
    ("reference", "def_name"),
    [
        ("settings:configure", "configure"),
        ("settings:Settings.resolve", "resolve"),  # classmethod over functools.wraps
        ("settings:Settings.read_file", "read_file"),  # staticmethod
        ("settings:Settings.value", "value"),  # property
        ("settings:Settings.wrapped", "wrapped"),  # functools.wraps alone
        ("settings:Settings.Inner.deep", "deep"),
    ],
)
def test_a_reference_resolves_to_its_function_and_def_node(
    settings: tuple[str, list[SourceFile]], reference: str, def_name: str
) -> None:
    name, sources = settings
    setup = resolve_setup(f"{name}.{reference}", sources)
    assert setup.node.name == def_name
    assert setup.source.module == f"{name}.settings"
    assert setup.function.__name__ == def_name
    assert setup.function.__code__.co_name == def_name


def test_only_the_body_is_exempt_not_decorators_or_defaults(
    settings: tuple[str, list[SourceFile]],
) -> None:
    name, sources = settings
    setup = resolve_setup(f"{name}.settings:Settings.resolve", sources)
    default, in_body = environs(setup)  # `environ=os.environ`, then `os.environ.get("B")`
    assert not setup.covers(default)
    assert setup.covers(in_body)
    assert not setup.covers(setup.node.decorator_list[0])
    assert not setup.covers(setup.node)


def test_a_default_argument_of_a_plain_function_is_not_exempt(
    settings: tuple[str, list[SourceFile]],
) -> None:
    name, sources = settings
    setup = resolve_setup(f"{name}.settings:configure", sources)
    default, in_body = environs(setup)
    assert (setup.covers(default), setup.covers(in_body)) == (False, True)


def test_the_decorated_function_is_found_not_the_wrapper(
    settings: tuple[str, list[SourceFile]],
) -> None:
    # co_firstlineno is the first decorator's line, and the wrapper's code is deco's.
    name, sources = settings
    setup = resolve_setup(f"{name}.settings:Settings.wrapped", sources)
    assert setup.node.lineno != setup.function.__code__.co_firstlineno
    assert setup.node.decorator_list


@pytest.mark.parametrize(
    ("reference", "match"),
    [
        ("settings", "package.module:qualified.name"),
        ("settings:", "package.module:qualified.name"),
        (":configure", "package.module:qualified.name"),
        ("settings:missing", "has no attribute"),
        ("settings:Settings.missing", "has no attribute"),
        ("settings:Settings", "not a function"),
        ("missing_module:f", "cannot import"),
    ],
)
def test_a_bad_reference_is_an_error(
    settings: tuple[str, list[SourceFile]], reference: str, match: str
) -> None:
    name, sources = settings
    prefix = "" if reference.startswith(":") else f"{name}."
    with pytest.raises(SourceError, match=match):
        resolve_setup(f"{prefix}{reference}", sources)


def test_a_reference_into_main_is_refused_without_importing_it(make_package: Make) -> None:
    name, root = make_package(
        {"__init__.py": "", "__main__.py": "def main(): ...\nraise SystemExit(3)\n"}
    )
    with pytest.raises(SourceError, match="__main__"):
        resolve_setup(f"{name}.__main__:main", list_sources(root, name))
    assert f"{name}.__main__" not in sys.modules


@pytest.mark.parametrize("body", ["raise SystemExit(0)", "raise ValueError('boom')"])
def test_a_setup_module_that_exits_or_raises_on_import_is_an_error(
    make_package: Make, body: str
) -> None:
    name, root = make_package({"__init__.py": "", "setup.py": f"{body}\ndef f(): ...\n"})
    with pytest.raises(SourceError, match="cannot import"):
        resolve_setup(f"{name}.setup:f", list_sources(root, name))


def test_a_function_defined_outside_the_listed_source_is_an_error(make_package: Make) -> None:
    name, root = make_package({"__init__.py": "from os.path import join\n"})
    with pytest.raises(SourceError, match="outside"):
        resolve_setup(f"{name}:join", list_sources(root, name))


def test_a_lambda_is_not_a_setup_function(make_package: Make) -> None:
    name, root = make_package({"__init__.py": "configure = lambda: None\n"})
    with pytest.raises(SourceError, match="lambda"):
        resolve_setup(f"{name}:configure", list_sources(root, name))


def test_source_that_changed_since_import_is_an_error(make_package: Make) -> None:
    name, root = make_package({"__init__.py": "def configure():\n    pass\n"})
    resolve_setup(f"{name}:configure", list_sources(root, name))  # imports it
    (root / "__init__.py").write_text("\n\ndef configure():\n    pass\n")
    with pytest.raises(SourceError, match="no def configure"):
        resolve_setup(f"{name}:configure", list_sources(root, name))


def test_a_star_import_or_one_past_the_top_package_binds_nothing() -> None:
    source = parse("from os import *\nfrom ... import far\nenviron\nfar", "a.mod")
    assert [source.qualified_names(e) for e in expressions(source)] == [{"environ"}, {"far"}]
