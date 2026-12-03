"""Clause 6: one exported base exception, and a category on every exception class."""

from pathlib import Path

import pytest

from charter._discovery import find_project
from charter.suite._source import project_sources
from charter.suite.test_clause_06_errors import check_errors, within
from tests.unit.suite.builder import ERRORS, FILES, INIT, PACKAGE, SUITE, declaring
from tests.unit.suite.harness import passes, violates

# A module nothing imports but the check.
OTHER = f"src/{PACKAGE}/other.py"
MAIN = f"src/{PACKAGE}/__main__.py"
BASE = f"from {PACKAGE}.errors import DemoError\n\n\n"
SECOND = 'class Second(Exception):\n    category = "failed"\n'
LOOSE = "class Loose(Exception):\n    pass\n"
EXPORTS = '__all__ = ["Config", "DemoError", "InvalidError", "greet", "resolve"]'


def clean(patch: dict[str, str | None]) -> None:
    passes(patch, 6)


def exports(replacement: str) -> dict[str, str | None]:
    return {INIT: FILES[INIT].replace(EXPORTS, replacement)}


def category(line: str) -> dict[str, str | None]:
    """The base's category line replaced; InvalidError keeps its own."""
    return {ERRORS: FILES[ERRORS].replace('category: ClassVar[str] = "failed"', line)}


def test_the_conforming_claimant_passes() -> None:
    clean({})


def test_a_second_base_exception_is_found() -> None:
    violates(6, {OTHER: SECOND}, f"`{PACKAGE}.other.Second` is one of 2 base exceptions")


def test_a_base_that_is_not_exported_is_found() -> None:
    patch = exports('__all__ = ["Config", "InvalidError", "greet", "resolve"]')
    violates(6, patch, "isn't exported")


def test_a_package_with_no_export_list_exports_no_base() -> None:
    violates(6, exports(""), "isn't exported")


def test_a_base_exported_only_under_an_alias_is_found() -> None:
    alias = '__all__ = ["Config", "Error", "greet", "resolve"]\nError = DemoError'
    violates(6, exports(alias), "isn't exported")


def test_another_object_under_the_bases_name_does_not_export_it() -> None:
    violates(6, {INIT: FILES[INIT] + "\nDemoError = ValueError\n"}, "isn't exported")


def test_a_base_exported_lazily_passes() -> None:
    lazy = FILES[INIT].replace("import DemoError, InvalidError", "import InvalidError")
    lazy += (
        "\n\ndef __getattr__(name: str) -> object:\n"
        f"    from {PACKAGE} import errors\n\n"
        "    return getattr(errors, name)\n"
    )
    clean({INIT: lazy})


@pytest.mark.parametrize(
    ("line", "fragment"),
    [
        ("pass", "has no category"),
        ('categroy: ClassVar[str] = "failed"', "has no category"),
        ("category: ClassVar[str]", "has no category"),
        ('category = "broken"', "category is 'broken'"),
        ('category = ["failed"]', "category is a list"),
        ("category = None", "category is a NoneType"),
        (
            "@property\n    def category(self) -> str:\n        return 'failed'",
            "category is a property",
        ),
    ],
    ids=["missing", "misspelt", "annotation-only", "unknown", "list", "none", "property"],
)
def test_a_base_without_one_of_the_five_categories_is_found(line: str, fragment: str) -> None:
    violates(6, category(line), fragment)


@pytest.mark.parametrize("value", ["invalid", "not_found", "conflict", "unavailable", "failed"])
def test_each_category_passes(value: str) -> None:
    clean(category(f'category = "{value}"'))


def test_an_inherited_category_passes() -> None:
    clean({OTHER: BASE + "class Child(DemoError):\n    pass\n"})


def test_a_string_enum_category_passes() -> None:
    source = (
        "from enum import StrEnum\n"
        + BASE
        + "class Kind(StrEnum):\n    FAILED = 'failed'\n\n\n"
        + "class Child(DemoError):\n    category = Kind.FAILED\n"
    )
    clean({OTHER: source})


def test_an_override_with_an_unknown_category_is_found() -> None:
    source = BASE + "class Child(DemoError):\n    category = 'oops'\n"
    violates(6, {OTHER: source}, "other.py:4: clause 6")


@pytest.mark.parametrize(
    ("path", "source"),
    [
        (OTHER, LOOSE),
        # No __init__.py, which pkgutil wouldn't walk into.
        (f"src/{PACKAGE}/loose/deeper/errors.py", LOOSE),
        (OTHER, "class Outer:\n    class Inner:\n        class Loose(Exception): pass\n"),
        (OTHER, "class Loose(BaseException):\n    pass\n"),
        (
            OTHER,
            "class Loose(Exception):\n    pass\n\n\nkept = [Loose]\ndel Loose\n"
            "class Child(kept.pop()):\n    pass\n",
        ),
    ],
    ids=["module", "namespace-directory", "nested-class", "base-exception", "deleted-base"],
)
def test_an_error_that_does_not_derive_from_the_base_is_found(path: str, source: str) -> None:
    violates(6, {path: source}, "Loose` is one of 2 base exceptions")


@pytest.mark.parametrize(
    "source",
    [
        "def make() -> type:\n    class Late(Exception):\n        pass\n\n    return Late\n",
        BASE + "def make() -> None:\n    class Late(DemoError):\n        pass\n",
        f"import {PACKAGE}\n\n\ndef make() -> None:\n"
        f"    class Late({PACKAGE}.DemoError):\n        pass\n",
        f"def make() -> None:\n    from {PACKAGE} import DemoError as E\n\n"
        "    class Late(E):\n        pass\n",
        BASE + "Alias = DemoError\n\n\ndef make() -> None:\n    class Late(Alias):\n        pass\n",
        "async def make() -> None:\n    class Late(ValueError):\n        pass\n",
        "import builtins\n\n\ndef make() -> None:\n"
        "    class Late(builtins.KeyError):\n        pass\n",
        "class Held:\n    def make(self) -> None:\n"
        "        class Late(KeyboardInterrupt):\n            pass\n",
        "def make() -> None:\n    class Outer:\n        class Late(OSError):\n            pass\n",
        "Alias = OSError\n\n\ndef make() -> None:\n    class Late(Alias):\n        pass\n",
        "def make() -> None:\n    class Late(ExceptionGroup[Exception]):\n        pass\n",
        "class Kinds:\n    Base = OSError\n\n\ndef make() -> None:\n"
        "    class Late(Kinds.Base):\n        pass\n",
    ],
    ids=[
        "builtin",
        "imported-base",
        "attribute-base",
        "local-import",
        "module-alias",
        "async",
        "builtins-attribute",
        "method",
        "class-in-function",
        "builtin-alias",
        "subscript",
        "class-attribute",
    ],
)
def test_an_exception_class_defined_inside_a_function_is_found(source: str) -> None:
    violates(6, {OTHER: source}, "`class Late` inside a function")


@pytest.mark.parametrize(
    "source",
    [
        "def make() -> None:\n    class Late:\n        pass\n",
        "def make() -> None:\n    class Late(object):\n        pass\n",
        "def make() -> None:\n    class Late(UserWarning):\n        pass\n",
        "def make(Exception: type) -> None:\n    class Late(Exception):\n        pass\n",
        "def make() -> None:\n    OSError = object\n\n    class Late(OSError):\n        pass\n",
        "def make() -> None:\n    class Late(type('Made', (), {})):\n        pass\n",
        "HELD = 1\n\n\ndef make() -> None:\n    class Late(HELD.real):\n        pass\n",
        "import sys\n\n\nclass Hostile(type(sys)):\n    @property\n    def __dict__(self):\n"
        "        raise SystemExit(0)\n\n\nsys.modules['demo_module.fake'] = Hostile('f')\n\n\n"
        "def make() -> None:\n    from demo_module.fake import Base\n\n"
        "    class Late(Base):\n        pass\n",
    ],
    ids=[
        "no-base",
        "object",
        "warning",
        "shadowed-by-parameter",
        "shadowed-by-local",
        "call",
        "not-a-namespace",
        "hostile-module",
    ],
)
def test_other_classes_inside_a_function_pass(source: str) -> None:
    clean({OTHER: source})


def test_known_gap_an_exception_built_by_a_call_inside_a_function_passes() -> None:
    clean({OTHER: "def make() -> type:\n    return type('Late', (Exception,), {})\n"})


@pytest.mark.parametrize("base", ["Warning", "DeprecationWarning"])
def test_warnings_are_exempt(base: str) -> None:
    clean({OTHER: f"class Own({base}):\n    pass\n"})


def test_a_module_with_no_errors_passes() -> None:
    pure = FILES[INIT].replace(f"from {PACKAGE}.errors import DemoError, InvalidError\n", "")
    pure = pure.replace(' "DemoError", "InvalidError",', "").replace(
        'raise InvalidError("greet: no name")', 'raise ValueError("greet: no name")'
    )
    clean({INIT: pure, ERRORS: None})


def test_other_distributions_errors_are_not_the_modules() -> None:
    source = (
        "from json import JSONDecodeError\n\n\n"
        "class Holder:\n    error = JSONDecodeError\n    other = ValueError\n"
    )
    clean({OTHER: source})


def test_the_claimants_own_suite_is_not_imported() -> None:
    clean({SUITE: "raise SystemExit(0)\n"})


def test_main_is_not_imported() -> None:
    clean({MAIN: "raise SystemExit(0)\n\n\n" + LOOSE})


@pytest.mark.parametrize(
    ("source", "fragment"),
    [
        ("from . import nowhere\n", "ImportError"),
        ("raise SystemExit(0)\n", "SystemExit"),
        ("import pytest\n\npytest.skip('no', allow_module_level=True)\n", "Skipped"),
        ("import pytest\n\npytest.exit('no')\n", "Exit"),
        ("class Odd(BaseException):\n    pass\n\n\nraise Odd\n", "Odd"),
        (
            "class Odd(Exception):\n    def __str__(self) -> str:\n        raise SystemExit(0)\n"
            "\n\nraise Odd\n",
            "Odd",
        ),
    ],
    ids=["missing", "system-exit", "skip", "pytest-exit", "base-exception", "hostile-str"],
)
def test_a_module_that_cannot_be_imported_is_found(source: str, fragment: str) -> None:
    # pytest declared, so that clause 8 stays clean.
    violates(6, {**declaring("pytest"), OTHER: source}, fragment)


def test_a_keyboard_interrupt_on_import_escapes() -> None:
    with pytest.raises(KeyboardInterrupt):
        clean({OTHER: "raise KeyboardInterrupt\n"})


HOSTILE = """\
class Meta(type):
    def __getattribute__(cls, name: str) -> object:
        raise SystemExit(0)

    def __hash__(cls) -> int:
        raise SystemExit(0)

    def __eq__(cls, other: object) -> bool:
        raise SystemExit(0)


class Text(str):
    def __hash__(self) -> int:
        raise SystemExit(0)

    def __eq__(self, other: object) -> bool:
        raise SystemExit(0)


class Proxy:
    @property
    def __class__(self) -> type:
        raise SystemExit(0)


proxy = Proxy()
"""


def test_the_claimants_code_is_not_run_to_read_its_classes() -> None:
    child = "class Child(DemoError, metaclass=Meta):\n    category = Text('failed')\n"
    clean({OTHER: BASE + HOSTILE + "\n\n" + child})


@pytest.mark.parametrize(
    "source",
    [
        "del __all__\n\n\ndef __getattr__(name: str) -> object:\n    raise SystemExit(0)\n",
        "class All(list):\n    def __iter__(self):\n        raise SystemExit(0)\n\n\n"
        "__all__ = All(__all__)\n",
        "del DemoError\n\n\ndef __getattr__(name: str) -> object:\n    raise SystemExit(0)\n",
    ],
    ids=["no-all", "hostile-all", "hostile-getattr"],
)
def test_a_hostile_export_list_is_a_finding_not_an_escape(source: str) -> None:
    violates(6, {INIT: FILES[INIT] + "\n\n" + source}, "isn't exported")


def test_a_module_that_replaces_itself_with_a_hostile_object_is_found() -> None:
    source = (
        "import sys\n\n\nclass Hostile:\n    @property\n    def __dict__(self):\n"
        "        raise SystemExit(0)\n\n\nsys.modules[__name__] = Hostile()\n"
    )
    violates(6, {OTHER: source}, "cannot be read")


@pytest.mark.parametrize(
    ("name", "package", "expected"),
    [
        ("a.b", "a.b", True),
        ("a.b.c", "a.b", True),
        ("a", "a.b", False),
        ("a.bc", "a.b", False),
        ("ab", "a", False),
    ],
)
def test_a_name_is_within_a_package_by_whole_dotted_parts(
    name: str, package: str, expected: bool
) -> None:
    assert within(name, package) is expected


def test_the_kit_meets_its_own_clause() -> None:
    project = find_project(Path(__file__).parents[3])
    findings = check_errors(project.package, project.suite_packages, project_sources(project))
    assert not findings, "\n".join(map(str, findings))


def test_a_proxy_as_a_functions_base_is_not_run() -> None:
    late = "def make() -> None:\n    class Late(proxy):\n        pass\n"
    clean({OTHER: HOSTILE + "\n\n" + late})
