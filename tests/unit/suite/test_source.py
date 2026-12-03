"""The suite's source model: listing, import aliases, TYPE_CHECKING and setup functions."""

import ast
import itertools
import sys
import textwrap
from collections.abc import Callable, Iterator
from importlib.metadata import distribution
from pathlib import Path

import pytest

from charter._discovery import Project
from charter.suite._source import (
    Finding,
    SetupFunction,
    SourceError,
    SourceFile,
    list_sources,
    project_sources,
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
    assert source.qualified_names(inside) == frozenset()  # a local: not os.environ, nor a builtin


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


# Review fixes


def test_a_decorator_without_wraps_hides_the_def_and_is_an_error(make_package: Make) -> None:
    name, root = make_package(
        {
            "__init__.py": """
                def deco(function):
                    def wrapper(*args):
                        return function(*args)

                    return wrapper


                @deco
                def configure():
                    pass
            """
        }
    )
    with pytest.raises(SourceError, match=r"decorator without functools\.wraps"):
        resolve_setup(f"{name}:configure", list_sources(root, name))


@pytest.mark.parametrize(
    ("text", "reference", "line"),
    [
        (
            """\
            class Settings:
                @property
                def level(self):
                    return 1

                @level.setter
                def level(self, value):
                    pass
            """,
            "Settings.level",
            3,
        ),
        ("if True:\n    def f(): ...\nelse:\n    def f(): ...\n", "f", 2),
        ("if False:\n    def f(): ...\nelse:\n    def f(): ...\n", "f", 4),
        ("try:\n    def f(): ...\nexcept ImportError:\n    def f(): ...\n", "f", 2),
        (
            "try:\n    import charter_absent\n\n    def f(): ...\n"
            "except ImportError:\n    def f(): ...\n",
            "f",
            6,
        ),
        (
            "if True:\n    class C:\n        def f(self): ...\n"
            "else:\n    class C:\n        def f(self): ...\n",
            "C.f",
            3,
        ),
    ],
    ids=["property-setter", "if", "else", "try", "except", "class-in-if"],
)
def test_any_of_the_same_named_defs_may_be_the_setup_function(
    make_package: Make, text: str, reference: str, line: int
) -> None:
    name, root = make_package({"__init__.py": text})
    assert resolve_setup(f"{name}:{reference}", list_sources(root, name)).node.lineno == line


@pytest.mark.parametrize(
    "text",
    [
        "if True:\n    @deco\n    def f(): ...\nelse:\n    def f(): ...\n",
        "try:\n    import charter_absent\nexcept ImportError:\n    @deco\n    def f(): ...\n",
        "def f(): ...\nf = deco(f)\n",
    ],
    ids=["if", "except", "reassigned"],
)
def test_a_wrapper_among_several_defs_is_still_an_error(make_package: Make, text: str) -> None:
    deco = "def deco(function):\n    def wrapper():\n        function()\n\n    return wrapper\n\n\n"
    name, root = make_package({"__init__.py": deco + text})
    with pytest.raises(SourceError, match=r"decorator without functools\.wraps"):
        resolve_setup(f"{name}:f", list_sources(root, name))


def test_an_import_with_a_fallback_def_resolves_to_the_import(make_package: Make) -> None:
    name, root = make_package(
        {
            "__init__.py": (
                "try:\n    from .fast import f\nexcept ImportError:\n    def f(): ...\n"
            ),
            "fast.py": "def f(): ...\n",
        }
    )
    assert resolve_setup(f"{name}:f", list_sources(root, name)).source.module == f"{name}.fast"


@pytest.mark.parametrize("package", ["charter_no_such_package", "charter_namespace"])
def test_a_project_whose_package_has_no_source_is_an_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, package: str
) -> None:
    (tmp_path / "charter_namespace").mkdir()  # a spec with no origin
    monkeypatch.syspath_prepend(str(tmp_path))
    project = Project(distribution=distribution("charter"), package=package, suite_packages=())
    with pytest.raises(SourceError, match=f"{package}: no installed package"):
        project_sources(project)


def test_a_re_export_still_resolves_to_its_def(make_package: Make) -> None:
    name, root = make_package(
        {
            "__init__.py": "from .impl import configure\nsetup = configure\n",
            "impl.py": "def configure():\n    pass\n",
        }
    )
    sources = list_sources(root, name)
    for reference in (f"{name}:configure", f"{name}:setup"):
        setup = resolve_setup(reference, sources)
        assert (setup.source.module, setup.node.name) == (f"{name}.impl", "configure")


@pytest.mark.parametrize(
    ("content", "match"),
    [
        (b"def broken(:\n", "not valid Python"),
        (b"x = 1\x00\n", "not valid Python"),
    ],
)
def test_a_file_that_does_not_parse_is_an_error_naming_it(
    make_package: Make, content: bytes, match: str
) -> None:
    name, root = make_package({"__init__.py": ""})
    (root / "bad.py").write_bytes(content)
    with pytest.raises(SourceError, match=rf"bad\.py: {match}"):
        list_sources(root, name)


def test_a_file_that_cannot_be_read_is_an_error_naming_it(
    make_package: Make, monkeypatch: pytest.MonkeyPatch
) -> None:
    name, root = make_package({"__init__.py": "", "bad.py": ""})
    read_bytes = Path.read_bytes

    def refuse(path: Path) -> bytes:
        if path.name == "bad.py":
            raise PermissionError(13, "Permission denied")
        return read_bytes(path)

    monkeypatch.setattr(Path, "read_bytes", refuse)
    with pytest.raises(SourceError, match=r"bad\.py: unreadable source: .*Permission denied"):
        list_sources(root, name)


def test_listing_follows_directory_symlinks_once(make_package: Make, tmp_path: Path) -> None:
    name, root = make_package({"__init__.py": ""})
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "c.py").write_text("")
    (root / "linked").symlink_to(outside, target_is_directory=True)
    (root / "loop").symlink_to(root, target_is_directory=True)  # a cycle back to the package
    assert [s.module for s in list_sources(root, name)] == [name, f"{name}.linked.c"]


def test_a_lookup_that_exits_is_an_error(make_package: Make) -> None:
    name, root = make_package(
        {
            "__init__.py": """
                class Sneaky:
                    def __getattr__(self, attribute):
                        raise SystemExit(0)


                thing = Sneaky()


                def __getattr__(attribute):
                    raise SystemExit(0)
            """
        }
    )
    sources = list_sources(root, name)
    with pytest.raises(SourceError, match="raised SystemExit"):
        resolve_setup(f"{name}:missing", sources)
    with pytest.raises(SourceError, match="raised SystemExit"):
        resolve_setup(f"{name}:thing", sources)  # unwrapping asks it for __wrapped__


def test_a_star_import_offers_its_base_as_a_candidate() -> None:
    source = parse("from os import *\nfrom ... import *\nenviron\ngetenv.x", "a.mod")
    assert [source.qualified_names(e) for e in expressions(source)[:2]] == [
        {"environ", "os.environ"},
        {"getenv.x", "os.getenv.x"},
    ]


def test_a_global_import_in_a_function_binds_at_module_scope() -> None:
    source = parse(
        """
        def setup():
            global o
            import os as o

        def later():
            return o.environ
        """
    )
    assert source.qualified_names(first(source, ast.Attribute)) == {"os.environ"}


@pytest.mark.parametrize(
    "shadow",
    [
        "print = log.info",
        "def print(*args): ...",
        "class print: ...",
        "for print in []: ...",
        "with open('f') as print: ...",
        "try: ...\nexcept Exception as print: ...",
        "import logging as print",
    ],
)
def test_a_local_binding_shadows_a_builtin_or_an_import(shadow: str) -> None:
    source = parse(f"from os import environ\n{shadow}\nprint\nenviron\n")
    names = [n for n in ast.walk(source.tree) if isinstance(n, ast.Name)]
    *_, uses_print, uses_environ = sorted(names, key=lambda n: (n.lineno, n.col_offset))
    assert "print" not in source.qualified_names(uses_print)
    assert source.qualified_names(uses_environ) == {"os.environ"}


def test_a_local_binding_in_a_function_shadows_a_module_import() -> None:
    source = parse("import os\ndef f():\n    os = None\n    return os.environ\n")
    assert source.qualified_names(first(source, ast.Attribute)) == frozenset()


def test_an_unshadowed_builtin_resolves_to_itself() -> None:
    source = parse("def f(x):\n    y = x\n    print(y)\n")
    call = first(source, ast.Call)
    assert source.qualified_names(call.func) == {"print"}


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # A comprehension's variable stays inside it; its first iterable is read outside.
        ("import os as o\n[o for o in o.x]\no", {"os"}),
        ("import os as o\n[o for o in o.x]\no.x", {"os.x"}),
        # A walrus in a comprehension binds in the scope around it.
        ("[(print := 1) for _ in ()]\nprint", set()),
        # nonlocal binds in the enclosing function.
        (
            "def outer():\n    def inner():\n        nonlocal o\n        import os as o\n"
            "    o = None\n    return o\no",
            {"o"},
        ),
        ("match 1:\n    case {**print}: ...\nprint", set()),
        ("f = lambda print: print\nprint", {"print"}),
    ],
)
def test_comprehension_walrus_nonlocal_match_and_lambda_scopes(
    text: str, expected: set[str]
) -> None:
    source = parse(text)
    last = source.tree.body[-1]
    assert isinstance(last, ast.Expr)
    assert source.qualified_names(last.value) == expected


def test_nonlocal_import_binds_in_the_enclosing_function() -> None:
    source = parse(
        "def outer():\n    o = None\n    def inner():\n        nonlocal o\n        import os as o\n"
        "    return o.environ\n"
    )
    assert source.qualified_names(first(source, ast.Attribute)) == {"os.environ"}


# What a node imports


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("import a.b, c as d", ["a.b", "c"]),
        ("from a.b import c, d as e", ["a.b.c", "a.b.d"]),
        ("from a import *", ["a"]),
        ("from . import x", ["pkg.x"]),
        ("from .x import y", ["pkg.x.y"]),
        ("from ... import x", []),  # beyond the top-level package
        ("__import__('a.b')", ["a.b"]),
        ("__import__('.a')", []),
        ("__import__('')", []),
        ("__import__(1)", []),
        # A level other than a literal 0 makes the name relative, or unknown.
        ("__import__('a', None, None, (), 0)", ["a"]),
        ("__import__('a', level=0)", ["a"]),
        ("__import__('a', globals(), None, (), 1)", []),
        ("__import__('a', level=1)", []),
        ("__import__('a', level=n)", []),
        ("__import__('a', None, None, (), False)", ["a"]),  # False is 0 to __import__
        ("import importlib\nimportlib.__import__('a', level=2)", ["importlib"]),
        ("import importlib\nimportlib.import_module('a', 'pkg')", ["importlib", "a"]),
        ("len('a')", []),
    ],
)
def test_what_a_node_imports_is_given_by_absolute_name(text: str, expected: list[str]) -> None:
    source = parse(text)
    assert [name for node in ast.walk(source.tree) for name in source.imported(node)] == expected


_HOSTILE = (
    "class Hostile(Exception):\n"
    "    def __repr__(self) -> str:\n        raise SystemExit(0)\n\n"
    "    __str__ = __repr__\n\n\n"
)


@pytest.mark.parametrize(
    "body",
    [
        _HOSTILE + "raise Hostile\n",
        _HOSTILE + "def __getattr__(name: str) -> object:\n    raise Hostile\n",
        "class Proxy:\n    @property\n    def __class__(self) -> type:\n"
        "        raise SystemExit(0)\n\n\nf = Proxy()\n",
        "class Meta(type):\n    @property\n    def __name__(cls) -> str:\n"
        "        raise SystemExit(0)\n\n\nclass Odd(metaclass=Meta):\n    pass\n\n\nf = Odd()\n",
    ],
    ids=["import", "getattr", "hostile-class-property", "hostile-type-name"],
)
def test_a_hostile_setup_target_is_a_source_error(make_package: Make, body: str) -> None:
    name, root = make_package({"__init__.py": "", "hostile.py": body})
    with pytest.raises(SourceError):
        resolve_setup(f"{name}.hostile:f", list_sources(root, name))
