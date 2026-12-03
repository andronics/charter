"""The stdlib interpreter of the keywords the manifest schema uses (design record 0002)."""

from typing import Any

import pytest

from charter import CharterError
from charter._schema import violations

DRAFT = "https://json-schema.org/draft/2020-12/schema"


def pointers(instance: object, schema: dict[str, Any]) -> list[str]:
    return [violation.pointer for violation in violations(instance, schema)]


@pytest.mark.parametrize(
    ("schema", "good", "bad"),
    [
        ({"type": "object"}, {}, []),
        ({"type": "array"}, [], "a"),
        ({"type": "string"}, "a", 1),
        ({"required": ["a"]}, {"a": 1}, {}),
        ({"properties": {"a": {"type": "string"}}}, {"a": "x"}, {"a": 1}),
        ({"additionalProperties": False}, {}, {"a": 1}),
        ({"properties": {"a": {}}, "additionalProperties": {"type": "string"}}, {"a": 1}, {"b": 1}),
        ({"items": {"type": "string"}}, ["a"], ["a", 1]),
        ({"contains": {"pattern": "^a"}}, ["b", "a"], ["b"]),
        ({"minItems": 1}, [1], []),
        ({"uniqueItems": True}, [1, True, "1"], ["a", "a"]),
        ({"uniqueItems": True}, [{"a": 1}, {"a": True}], [{"a": [1]}, {"a": [1.0]}]),
        ({"minLength": 2}, "ab", "a"),
        ({"pattern": "b+"}, "abc", "ac"),
        ({"if": {"required": ["a"]}, "then": {"required": ["b"]}}, {"c": 1}, {"a": 1}),
    ],
)
def test_each_keyword(schema: dict[str, Any], good: object, bad: object) -> None:
    assert violations(good, schema) == []
    assert violations(bad, schema)


def test_uniqueness_can_be_turned_off() -> None:
    assert violations(["a", "a"], {"uniqueItems": False}) == []


@pytest.mark.parametrize(
    "keyword",
    [
        {"required": ["a"]},
        {"minItems": 1},
        {"minLength": 1},
        {"pattern": "a"},
        {"contains": {}},
        {"additionalProperties": False},
    ],
)
def test_a_keyword_ignores_instances_of_other_types(keyword: dict[str, Any]) -> None:
    assert violations(7, keyword) == []


def test_then_without_if_is_ignored() -> None:
    assert violations({}, {"then": {"required": ["a"]}}) == []


def test_annotations_are_read_and_ignored() -> None:
    schema = {"$schema": DRAFT, "$id": "x", "title": "t", "description": "d", "default": []}
    assert violations(1, schema) == []


def test_violations_name_the_value_by_json_pointer() -> None:
    schema = {
        "properties": {"a/b~c": {"items": {"type": "string"}}},
        "additionalProperties": False,
    }
    assert pointers({"a/b~c": ["x", 2], "d": 1}, schema) == ["/a~1b~0c/1", "/d"]
    assert pointers([], {"type": "object"}) == [""]


@pytest.mark.parametrize(
    "schema",
    [
        {"maxLength": 1},
        {"type": "integer"},
        {"type": ["string", "array"]},
        {"$schema": "http://json-schema.org/draft-07/schema#"},
        # Found even where no instance would reach it.
        {"properties": {"a": {"enum": [1]}}},
        {"items": {"$ref": "#"}},
        {"if": {"const": 1}},
        {"then": {"anyOf": []}},
    ],
)
def test_anything_the_interpreter_does_not_implement_raises(schema: dict[str, Any]) -> None:
    with pytest.raises(CharterError, match="schema"):
        violations({}, schema)


def test_the_end_anchor_is_the_end_of_the_string() -> None:
    # Python's $ also matches before a trailing newline; ECMA-262's does not.
    assert violations("charter-v1\n", {"pattern": "^charter-v1$"})
    assert violations("charter-v1", {"pattern": "^charter-v1$"}) == []


def test_a_dollar_that_is_not_an_anchor_stays_literal() -> None:
    assert violations("a$", {"pattern": r"^a\$$"}) == []
    assert violations("$", {"pattern": "^[$]$"}) == []
    assert violations("]", {"pattern": r"^[\]$]$"}) == []


@pytest.mark.parametrize(
    "pattern",
    [
        r"\d",
        r"\W",
        r"[\s]",
        r"a\b",
        r"a\Z",
        "(?=a)",
        "(?!a)",
        "(?<=a)",
        "(?<!a)",
        "(?i)a",
        "a.c",
        "[]a]",
        "[^]a]",
        "[[a]",
        "a++",
        "a*+",
        "a{,2}",
        "(",
        "a\\",
    ],
)
def test_a_pattern_the_two_dialects_read_differently_raises(pattern: str) -> None:
    with pytest.raises(CharterError, match="pattern"):
        violations("a", {"pattern": pattern})


def test_a_plain_group_is_allowed() -> None:
    assert violations("abab", {"pattern": "^(?:ab)+$"}) == []
