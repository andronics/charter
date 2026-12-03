"""Clause 2: `__all__` lists unique names that resolve, and the surface matches the snapshot."""

import json
from pathlib import Path

import pytest

from charter.suite._source import list_sources, type_name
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
