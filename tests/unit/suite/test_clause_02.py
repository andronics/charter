"""Clause 2: `__all__` lists unique names that resolve, and the surface matches the snapshot."""

import json
from pathlib import Path

import pytest

from charter.suite._source import SourceError, list_sources, type_name
from charter.suite.surface import Surface, differences, dumps, entry
from tests.unit.suite.builder import CONFIG, ERRORS, FILES, INIT, PACKAGE, SNAPSHOT
from tests.unit.suite.harness import passes, violates

ALL = '__all__ = ["Config", "DemoError", "InvalidError", "greet", "resolve"]'
GREET = "def greet(config: Config, name: str) -> str:"
OTHER = f"src/{PACKAGE}/other.py"


def init(old: str, new: str) -> dict[str, str | None]:
    assert old in FILES[INIT]
    return {INIT: FILES[INIT].replace(old, new)}


def with_all(names: str) -> dict[str, str | None]:
    return init(ALL, f"__all__ = {names}")


def test_no_all_is_found() -> None:
    violates(2, init(ALL + "\n", ""), f"{PACKAGE}/__init__.py:1: clause 2: no `__all__`")


def test_a_dangling_name_is_found_at_the_line_of_all() -> None:
    patch = with_all('["Config", "DemoError", "InvalidError", "greet", "resolve", "gone"]')
    violates(2, patch, "__init__.py:10: clause 2: `__all__` lists 'gone', which demo_module lacks")


@pytest.mark.parametrize(
    ("names", "fragment"),
    [
        ('["Config", "Config", "DemoError", "InvalidError", "greet", "resolve"]', "more than once"),
        (
            '["Config", "DemoError", "InvalidError", "greet", "resolve", 1]',
            "holds a int, not a str",
        ),
        ('{"Config", "DemoError", "InvalidError", "greet", "resolve"}', "is a set, not a list"),
        ('"Config"', "is a str, not a list"),
    ],
    ids=["duplicate", "not-a-string", "set", "string"],
)
def test_a_malformed_all_is_found(names: str, fragment: str) -> None:
    violates(2, with_all(names), fragment)


def test_a_str_subclass_in_all_is_not_a_name() -> None:
    patch = with_all(
        '[*["Config", "DemoError", "InvalidError", "greet"], type("S", (str,), {})("x")]'
    )
    violates(2, patch, "holds a S, not a str")


def test_no_snapshot_is_found() -> None:
    violates(2, {SNAPSHOT: None}, f"{SNAPSHOT}:1: clause 2: no snapshot of the surface")


@pytest.mark.parametrize(
    ("text", "fragment"),
    [("{", "not JSON"), ("[]", "a JSON list, not an object"), ("\xff", "not JSON")],
    ids=["truncated", "list", "not-utf8"],
)
def test_an_unreadable_snapshot_is_found(text: str, fragment: str) -> None:
    violates(2, {SNAPSHOT: text}, fragment)


def test_a_name_added_is_found() -> None:
    source = (
        FILES[INIT].replace(ALL, ALL[:-1] + ', "extra"]') + "\n\ndef extra() -> None:\n    pass\n"
    )
    violates(2, {INIT: source}, "`extra` is exported but not in the snapshot")


def test_a_name_removed_is_found() -> None:
    violates(2, with_all('["Config", "DemoError", "InvalidError", "greet"]'), "`resolve` is in")


def test_a_parameter_renamed_is_found() -> None:
    patch = init(GREET, "def greet(config: Config, who: str) -> str:\n    name = who")
    violates(2, patch, "`greet.def`: the snapshot has")


def test_an_annotation_changed_is_found() -> None:
    violates(2, init(GREET, "def greet(config: Config, name: object) -> str:"), "name: object")


def test_a_return_annotation_changed_is_found() -> None:
    violates(2, init(GREET, "def greet(config: Config, name: str) -> object:"), "-> object")


@pytest.mark.parametrize(
    ("old", "new", "fragment"),
    [
        ("class InvalidError(DemoError):", "class InvalidError(Exception):", "InvalidError.def"),
        (
            "class DemoError(Exception):\n",
            "class DemoError(Exception):\n    def code(self) -> int:\n        return 1\n\n",
            "`DemoError.methods`: code is in the source only",
        ),
    ],
    ids=["base", "method-added"],
)
def test_a_class_changed_is_found(old: str, new: str, fragment: str) -> None:
    violates(2, {ERRORS: FILES[ERRORS].replace(old, new)}, fragment)


def test_a_dataclass_field_renamed_is_found() -> None:
    source = FILES[CONFIG].replace("    greeting: str", "    salutation: str")
    violates(2, {CONFIG: source.replace("Config(greeting=", "Config(salutation=")}, "salutation")


@pytest.mark.parametrize(
    "source",
    [
        "def __getattr__(name: str) -> object:\n    raise SystemExit(0)\n",
        # As pytest.skip does: a BaseException that isn't an Exception.
        "class Skip(BaseException):\n    pass\n\n\ndef __getattr__(name: str) -> object:\n"
        "    raise Skip\n",
    ],
    ids=["exit", "base-exception"],
)
def test_a_lookup_that_exits_or_skips_is_a_finding_not_a_pass(source: str) -> None:
    names = '["Config", "DemoError", "InvalidError", "greet", "resolve", "gone"]'
    violates(2, {INIT: FILES[INIT].replace(ALL, f"__all__ = {names}") + "\n\n" + source}, "raised")


def test_an_error_whose_message_raises_is_still_described() -> None:
    source = (
        "class _Bad(Exception):\n    def __str__(self) -> str:\n        raise SystemExit(0)\n\n\n"
        "def __getattr__(name: str) -> object:\n    raise _Bad\n"
    )
    names = '["Config", "DemoError", "InvalidError", "greet", "resolve", "gone"]'
    patch = {INIT: FILES[INIT].replace(ALL, f"__all__ = {names}") + "\n\n" + source}
    violates(2, patch, "looking it up raised _Bad")


def test_a_type_whose_name_raises_is_still_named() -> None:
    class Meta(type):
        @property
        def __name__(cls) -> str:  # type: ignore[override]  # the hostile case under test
            raise SystemExit(0)

    assert type_name(type(Meta("Odd", (), {})())) == "Odd"


def test_a_missing_all_that_getattr_answers_with_an_exit_is_a_finding() -> None:
    source = "def __getattr__(name: str) -> object:\n    raise SystemExit(0)\n"
    violates(
        2, {INIT: FILES[INIT].replace(ALL, "") + source}, "reading `__all__` raised SystemExit"
    )


def test_an_object_that_raises_when_read_is_a_finding() -> None:
    hostile = (
        "class _Hostile:\n"
        "    @property\n"
        "    def __wrapped__(self) -> object:\n"
        "        raise SystemExit(0)\n\n"
        "    def __call__(self) -> None:\n"
        "        pass\n\n\n"
        "greet = _Hostile()\n"
    )
    violates(2, {INIT: FILES[INIT] + "\n\n" + hostile}, "`greet`: reading what it is raised")


@pytest.mark.parametrize(
    "patch",
    [
        with_all('["resolve", "greet", "InvalidError", "DemoError", "Config"]'),
        init("    return join(", "    _LOGGER.debug('again')\n    return join("),
        init(ALL, ALL + "\n\n\ndef _private(x: int) -> int:\n    return x"),
        {SNAPSHOT: json.dumps(json.loads(FILES[SNAPSHOT]))},
        {OTHER: "def greet(other: int) -> None:\n    pass\n"},
    ],
    ids=["reordered", "body", "private-function", "compact-snapshot", "same-name-elsewhere"],
)
def test_what_leaves_the_surface_unchanged_passes(patch: dict[str, str | None]) -> None:
    passes(patch)


def test_known_gap_an_inherited_method_is_not_part_of_the_surface() -> None:
    base = "class _Base:\n    def inherited(self, any: int) -> None:\n        pass\n\n\n"
    header = "class DemoError(Exception)"
    errors = FILES[ERRORS].replace(f"{header}:", f"{base}class DemoError(_Base, Exception):")
    snapshot = FILES[SNAPSHOT].replace(header, "class DemoError(_Base, Exception)")
    passes({ERRORS: errors, SNAPSHOT: snapshot})


def exporting(source: str) -> dict[str, str | None]:
    """The claimant also exporting `extra`, which `source` defines in a module of its own."""
    names = ALL[:-1] + ', "extra"]'
    imported = f"from {PACKAGE}.other import extra\n\n{names}"
    return {**init(ALL, imported), OTHER: source}


OVERLOADS = "from typing import overload\n\n\n"


@pytest.mark.parametrize(
    ("source", "missing"),
    [
        ("def extra(a) -> None:\n    pass\n", "`extra`: no annotation on a"),
        ("def extra(a: int):\n    pass\n", "`extra`: no annotation on the return"),
        ("async def extra(a: int, /, *, b) -> None:\n    pass\n", "no annotation on b"),
        ("def extra(*a, **k) -> None:\n    pass\n", "no annotation on *a, **k"),
        ("def extra(self) -> None:\n    pass\n", "no annotation on self"),
        (
            "class extra:\n    def go(self, a) -> None:\n        pass\n",
            "`extra.go`: no annotation on a",
        ),
        (
            "class extra:\n    def go(self):\n        pass\n",
            "`extra.go`: no annotation on the return",
        ),
        (
            "class extra:\n    def __init__(self, a):\n        pass\n",
            "`extra.__init__`: no annotation on a",
        ),
        ("class extra:\n    def __len__(self):\n        return 0\n", "`extra.__len__`"),
        (
            "class extra:\n    @staticmethod\n    def go(a) -> None:\n        pass\n",
            "no annotation on a",
        ),
        (
            "class extra:\n    if True:\n        def go(self, a) -> None:\n            pass\n",
            "`extra.go`",
        ),
        (
            "class _C:\n    def go(self, a) -> None:\n        pass\n\n\nextra = _C().go\n",
            "`extra`: no annotation on a",
        ),
        (
            OVERLOADS + "@overload\ndef extra(a: int) -> int: ...\n"
            "@overload\ndef extra(a): ...\ndef extra(a):\n    return a\n",
            "`extra`: no annotation on a, the return",
        ),
    ],
    ids=[
        "parameter",
        "return",
        "keyword-only",
        "variadic",
        "function-self",
        "method-parameter",
        "method-return",
        "init-parameter",
        "dunder",
        "staticmethod",
        "conditional",
        "bound-method",
        "overload",
    ],
)
def test_an_exported_def_without_full_annotations_is_found(source: str, missing: str) -> None:
    violates(2, exporting(source), missing, resnapshot=True)


@pytest.mark.parametrize(
    "source",
    [
        "class extra:\n    def __init__(self, a: int):\n        pass\n\n"
        "    def go(self) -> None:\n        pass\n\n"
        "    @classmethod\n    def build(cls) -> None:\n        pass\n\n"
        "    def __new__(cls, a: int) -> 'extra':\n        return super().__new__(cls)\n\n"
        "    def _private(self, a):\n        pass\n",
        "def extra(a: int) -> None:\n    def inner(b):\n        pass\n",
        OVERLOADS + "@overload\ndef extra(a: int) -> int: ...\n"
        "@overload\ndef extra(a: str) -> str: ...\ndef extra(a):\n    return a\n",
        OVERLOADS + "class extra:\n    @overload\n    def go(self, a: int) -> int: ...\n"
        "    @overload\n    def go(self, a: str) -> str: ...\n"
        "    def go(self, a):\n        return a\n",
    ],
    ids=["class", "inner-function", "overloaded-function", "overloaded-method"],
)
def test_a_fully_typed_export_passes(source: str) -> None:
    passes(exporting(source), resnapshot=True)


def test_known_gap_an_exported_lambda_passes() -> None:
    passes(exporting("extra = lambda a: a\n"), resnapshot=True)


GOLDEN_SOURCE = '''\
"""Every form the surface renders, held byte for byte on each Python the kit supports."""

import enum
import functools
from dataclasses import dataclass, field
from typing import ClassVar, Generic, TypeVar

T = TypeVar("T")
LIMIT = 3


def plain(a, b=1, *args, c, d=f"{LIMIT!r:>3}", **kwargs):
    pass


async def asynchronous[X: (int, str)](a: X, /, b: "list[X]" = [], *, c: int | None = None) -> X:
    return a


@functools.cache
def cached(n: int = 0x10, m: float = 1e100, s: str = 'q"', t: bytes = b"\\n") -> int:
    return n


class Colour(enum.Enum):
    RED = 1
    GREEN = "green"
    _hidden = 3


@dataclass(frozen=True, slots=True)
class Record(Generic[T]):
    value: T
    items: list[int] = field(default_factory=list)
    _private: int = 0
    shared: ClassVar[str] = "s"

    def __init__(self, value: T) -> None:
        object.__setattr__(self, "value", value)

    def __enter__(self) -> "Record[T]":
        return self

    def _helper(self) -> None:
        pass

    @property
    def size(self) -> int:
        return 0

    @size.setter
    def size(self, value: int) -> None:
        pass

    @classmethod
    def build[U](cls, value: U) -> "Record[U]":
        return cls(value)

    if LIMIT:
        def conditional(self) -> None:
            pass

    class Nested:
        def ignored(self) -> None:
            pass


def _decorate(function):
    def wrapper(*args, **kwargs):
        return function(*args, **kwargs)

    return wrapper


@_decorate
def unwrapped(a: int) -> int:
    return a


lam = lambda x: x  # noqa: E731
'''

GOLDEN = """\
{
  "Colour": {
    "attributes": [
      "RED = 1",
      "GREEN = 'green'"
    ],
    "def": "class Colour(enum.Enum)",
    "kind": "class",
    "methods": {}
  },
  "LIMIT": {
    "kind": "int"
  },
  "Record": {
    "attributes": [
      "value: T",
      "items: list[int] = field(default_factory=list)",
      "shared: ClassVar[str] = 's'"
    ],
    "def": "@dataclass(frozen=True, slots=True) class Record(Generic[T])",
    "kind": "class",
    "methods": {
      "__enter__": [
        "def __enter__(self) -> 'Record[T]'"
      ],
      "__init__": [
        "def __init__(self, value: T) -> None"
      ],
      "build": [
        "@classmethod def build[U](cls, value: U) -> 'Record[U]'"
      ],
      "conditional": [
        "def conditional(self) -> None"
      ],
      "size": [
        "@property def size(self) -> int",
        "@size.setter def size(self, value: int) -> None"
      ]
    }
  },
  "T": {
    "kind": "TypeVar"
  },
  "asynchronous": {
    "def": "async def asynchronous[X: (int, str)](a: X, /, b: 'list[X]'=[], *, c: int | None=None) -> X",
    "kind": "function"
  },
  "cached": {
    "def": "@functools.cache def cached(n: int=16, m: float=1e+100, s: str='q\\"', t: bytes=b'\\\\n') -> int",
    "kind": "function"
  },
  "enum": {
    "kind": "module"
  },
  "field": {
    "kind": "function"
  },
  "lam": {
    "kind": "function"
  },
  "plain": {
    "def": "def plain(a, b=1, *args, c, d=f'{LIMIT!r:>3}', **kwargs)",
    "kind": "function"
  },
  "unwrapped": {
    "def": "def wrapper(*args, **kwargs)",
    "kind": "function"
  }
}
"""  # noqa: E501 - the file has the lines it has


def test_the_rendering_is_pinned_byte_for_byte(tmp_path: Path) -> None:
    """Run on 3.13 and 3.14 alike, this pins that both write the same file."""
    package = tmp_path / "golden_surface"
    package.mkdir()
    (package / "__init__.py").write_text(GOLDEN_SOURCE)
    namespace: dict[str, object] = {"__name__": "golden_surface"}
    exec(compile(GOLDEN_SOURCE, str(package / "__init__.py"), "exec"), namespace)  # noqa: S102
    sources = list_sources(package, "golden_surface")
    names = [
        "Colour", "LIMIT", "Record", "T", "asynchronous", "cached", "enum", "field", "lam",
        "plain", "unwrapped",
    ]  # fmt: skip
    rendered = {name: entry(namespace[name], sources) for name in names}
    assert dumps(rendered) == GOLDEN


def test_a_member_missing_from_one_side_is_named() -> None:
    old = {"C": {"kind": "class", "methods": {"a": ["def a(self)"]}}}
    new: Surface = {"C": {"kind": "class", "attributes": [], "methods": {}}}
    assert differences(old, new) == [
        "`C`: attributes is in the source only",
        "`C.methods`: a is in the snapshot only",
    ]


def rendered(tmp_path: Path, files: dict[str, str], names: list[str]) -> dict[str, object]:
    """Each name's entry, from a package `rendered_surface` of `files`, each executed in place."""
    package = tmp_path / "rendered_surface"
    for relative, text in files.items():
        (package / relative).parent.mkdir(parents=True, exist_ok=True)
        (package / relative).write_text(text)
    sources = list_sources(package, "rendered_surface")
    init: dict[str, object] = {}
    for relative, text in files.items():
        module = "rendered_surface." + relative.removesuffix(".py").replace("/", ".")
        namespace: dict[str, object] = {"__name__": module.removesuffix(".__init__")}
        exec(compile(text, str(package / relative), "exec"), namespace)  # noqa: S102
        if relative == "__init__.py":
            init = namespace
    return {name: entry(init[name], sources) for name in names}


def test_aliases_have_one_kind_on_every_python(tmp_path: Path) -> None:
    source = (
        "from typing import List, Optional, Union\n\n"
        "A = int | str\nB = Optional[int]\nC = Union[int, str]\nD = list[int]\nE = List[int]\n"
    )
    assert rendered(tmp_path, {"__init__.py": source}, ["A", "B", "C", "D", "E"]) == {
        "A": {"kind": "Union"},
        "B": {"kind": "Union"},
        "C": {"kind": "Union"},
        "D": {"kind": "GenericAlias"},
        "E": {"kind": "GenericAlias"},
    }


def test_the_overloads_of_a_function_are_recorded(tmp_path: Path) -> None:
    source = (
        "import typing\nfrom typing import overload\n\n\n"
        "@overload\ndef f(x: int) -> int: ...\n\n\n"
        "@typing.overload\ndef f(x: str) -> str: ...\n\n\n"
        "def f(x: object) -> object:\n    return x\n\n\n"
        "def g(x: int) -> int:\n    return x\n"
    )
    assert rendered(tmp_path, {"__init__.py": source}, ["f", "g"]) == {
        "f": {
            "kind": "function",
            "def": "def f(x: object) -> object",
            "overloads": [
                "@overload def f(x: int) -> int",
                "@typing.overload def f(x: str) -> str",
            ],
        },
        "g": {"kind": "function", "def": "def g(x: int) -> int"},
    }


def test_a_class_whose_module_is_reassigned_is_still_rendered(tmp_path: Path) -> None:
    source = (
        "class Moved:\n    __module__ = 'elsewhere'\n\n    def go(self) -> None:\n        pass\n"
    )
    assert rendered(tmp_path, {"__init__.py": source, "other.py": "X = 1\n"}, ["Moved"]) == {
        "Moved": {
            "kind": "class",
            "def": "class Moved",
            "attributes": ["__module__ = 'elsewhere'"],
            "methods": {"go": ["def go(self) -> None"]},
        }
    }


def test_a_class_that_could_be_either_of_two_is_a_finding(tmp_path: Path) -> None:
    text = "class Twin:\n    __module__ = 'elsewhere'\n"
    with pytest.raises(SourceError, match="Twin"):
        rendered(tmp_path, {"__init__.py": text, "copy.py": text}, ["Twin"])


def test_an_exported_bound_method_records_its_function(tmp_path: Path) -> None:
    source = (
        "class _Greeter:\n    def hello(self, name: str) -> str:\n        return name\n\n"
        "    @classmethod\n    def build(cls, n: int) -> '_Greeter':\n        return cls()\n\n\n"
        "hello = _Greeter().hello\nbuild = _Greeter.build\n"
    )
    assert rendered(tmp_path, {"__init__.py": source}, ["hello", "build"]) == {
        "hello": {"kind": "method", "def": "def hello(self, name: str) -> str"},
        "build": {"kind": "method", "def": "@classmethod def build(cls, n: int) -> '_Greeter'"},
    }


def test_dunder_members_assigned_in_a_class_body_are_recorded(tmp_path: Path) -> None:
    source = (
        "class Point:\n    __slots__ = ('x',)\n    __match_args__: tuple[str] = ('x',)\n"
        "    __hash__ = None\n    _private = 1\n"
    )
    assert rendered(tmp_path, {"__init__.py": source}, ["Point"])["Point"] == {
        "kind": "class",
        "def": "class Point",
        "attributes": [
            "__slots__ = ('x',)",
            "__match_args__: tuple[str] = ('x',)",
            "__hash__ = None",
        ],
        "methods": {},
    }


SUBMODULE = f"src/{PACKAGE}/extras.py"
WITH_SUBMODULE = FILES[INIT].replace(ALL, ALL[:-1] + ', "extras"]')


def test_a_submodule_in_all_resolves_as_a_star_import_does() -> None:
    """Imported if the package lacks it, so the suite and the command agree whatever ran first."""
    entry = '  "extras": {\n    "kind": "module"\n  },\n  "greet"'
    snapshot = FILES[SNAPSHOT].replace('  "greet"', entry)
    passes({INIT: WITH_SUBMODULE, SUBMODULE: "VALUE = 1\n", SNAPSHOT: snapshot})


def test_a_submodule_in_all_that_fails_to_import_is_a_finding() -> None:
    patch = {INIT: WITH_SUBMODULE, SUBMODULE: "raise SystemExit(0)\n"}
    violates(2, patch, "`__all__` lists 'extras': importing it raised SystemExit")


FACTORY = (
    "class _Factory:\n    def make(self) -> object:\n"
    "        def inner(a) -> None:\n            pass\n\n"
    "        return inner\n\n\nextra = _Factory().make()\n"
)
CONDITIONAL = (
    "class _C:\n    try:\n        if True:\n"
    "            def go(self) -> None:\n                pass\n"
    "    finally:\n        pass\n\n\nextra = _C.go\n"
)


def test_a_function_inside_a_method_keeps_its_first_parameter() -> None:
    violates(2, exporting(FACTORY), "no annotation on a", resnapshot=True)


def test_a_def_under_if_or_try_in_a_class_body_is_a_method() -> None:
    passes(exporting(CONDITIONAL), resnapshot=True)


@pytest.mark.parametrize(
    "source",
    [
        "def _impl(self, a) -> None:\n    pass\n\n\nclass extra:\n    go = _impl\n",
        "class extra:\n    def _impl(self, a) -> None:\n        pass\n\n    go = _impl\n",
    ],
    ids=["module-function", "private-method"],
)
def test_a_method_assigned_in_the_class_body_is_checked(source: str) -> None:
    violates(2, exporting(source), "`extra.go`: no annotation on a", resnapshot=True)


@pytest.mark.parametrize(
    "source",
    [
        "from os.path import join as _join\n\n\nclass extra:\n    go = _join\n",
        "def _impl(a):\n    pass\n\n\nclass extra:\n    go = staticmethod(_impl)\n",
    ],
    ids=["imported", "wrapped-by-call"],
)
def test_known_gap_a_method_assigned_any_other_way_passes(source: str) -> None:
    passes(exporting(source), resnapshot=True)


def test_known_gap_what_an_exported_submodule_holds_is_not_checked() -> None:
    patch = {INIT: WITH_SUBMODULE, SUBMODULE: "def untyped(a):\n    pass\n"}
    passes(patch, resnapshot=True)
