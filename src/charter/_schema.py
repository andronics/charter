"""A stdlib interpreter of exactly the JSON Schema keywords the manifest schema uses.

Anything else raises, so a schema change that needs more fails the kit's tests instead of passing
unchecked (design record 0002, decision 8).
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from charter._errors import CharterError

DRAFT = "https://json-schema.org/draft/2020-12/schema"

_ANNOTATIONS = frozenset({"$schema", "$id", "title", "description", "default"})
_KEYWORDS = _ANNOTATIONS | {
    "properties",
    "additionalProperties",
    "items",
    "contains",
    "if",
    "then",
    "type",
    "required",
    "minItems",
    "uniqueItems",
    "minLength",
    "pattern",
}
_SUBSCHEMAS = ("additionalProperties", "items", "contains", "if", "then")
_TYPES: dict[str, type] = {"object": dict, "array": list, "string": str}

Schema = Mapping[str, Any] | bool


@dataclass(frozen=True)
class Violation:
    pointer: str  # the JSON Pointer of the offending value; "" is the whole instance
    message: str


def violations(instance: object, schema: Schema) -> list[Violation]:
    """Every way `instance` breaks `schema`; empty means it is valid."""
    _check(schema)
    return _apply(instance, schema, "")


def _check(schema: Schema) -> None:
    """Refuse the whole schema up front, including the parts no instance would reach."""
    if isinstance(schema, bool):
        return
    unknown = sorted(set(schema) - _KEYWORDS)
    if unknown:
        raise CharterError(f"schema: unsupported keyword {', '.join(unknown)}")
    if schema.get("$schema", DRAFT) != DRAFT:
        raise CharterError(f"schema: unsupported dialect {schema['$schema']}")
    if "type" in schema and (not isinstance(schema["type"], str) or schema["type"] not in _TYPES):
        raise CharterError(f"schema: unsupported type {schema['type']!r}")
    if "pattern" in schema:
        _compile(schema["pattern"])
    for sub in schema.get("properties", {}).values():
        _check(sub)
    for key in _SUBSCHEMAS:
        if key in schema:
            _check(schema[key])


def _compile(pattern: str) -> re.Pattern[str]:
    """An ECMA-262 pattern as a Python one, refusing what the two dialects read differently."""
    refused = CharterError(f"schema: unsupported pattern {pattern!r}")
    out: list[str] = []
    in_class = False
    i = 0
    while i < len(pattern):
        char, rest = pattern[i], pattern[i + 1 :]
        if char == "\\":
            # \d, \w, \s and \b differ, as do others such as \Z; escaped punctuation does not.
            if not rest or (rest[0].isascii() and rest[0].isalnum()):
                raise refused
            out.append(pattern[i : i + 2])
            i += 2
            continue
        if in_class:
            if char == "[":
                raise refused
            in_class = char != "]"
        elif char == "[":
            # A leading ] is a literal to Python and the end of an empty class to ECMA-262.
            if rest.startswith(("]", "^]")):
                raise refused
            in_class = True
        elif (
            char == "."  # the two exclude different line terminators
            or (char == "(" and rest.startswith("?") and not rest.startswith("?:"))
            or (char in "*+?}" and rest.startswith("+"))  # possessive in Python only
            or (char == "{" and rest.startswith(","))
        ):
            raise refused
        elif char == "$":
            char = r"\Z"  # Python's $ also matches before a trailing newline
        out.append(char)
        i += 1
    try:
        return re.compile("".join(out))
    except re.error as error:
        raise refused from error


def _apply(value: object, schema: Schema, pointer: str) -> list[Violation]:
    if isinstance(schema, bool):
        return [] if schema else [Violation(pointer, "is not allowed")]
    found: list[Violation] = []
    if "type" in schema and not isinstance(value, _TYPES[schema["type"]]):
        found.append(Violation(pointer, f"is not of type {schema['type']}"))
    if isinstance(value, dict):
        found += _apply_object(value, schema, pointer)
    elif isinstance(value, list):
        found += _apply_array(value, schema, pointer)
    elif isinstance(value, str):
        if len(value) < schema.get("minLength", 0):
            found.append(Violation(pointer, f"is shorter than {schema['minLength']}"))
        if "pattern" in schema and not _compile(schema["pattern"]).search(value):
            found.append(Violation(pointer, f"{value!r} does not match {schema['pattern']}"))
    if "if" in schema and "then" in schema and not _apply(value, schema["if"], pointer):
        found += _apply(value, schema["then"], pointer)
    return found


def _apply_object(
    value: dict[str, object], schema: Mapping[str, Any], pointer: str
) -> list[Violation]:
    found = [
        Violation(pointer, f"{name!r} is required")
        for name in schema.get("required", ())
        if name not in value
    ]
    properties = schema.get("properties", {})
    for name, item in value.items():
        sub = properties.get(name, schema.get("additionalProperties", True))
        found += _apply(item, sub, f"{pointer}/{name.replace('~', '~0').replace('/', '~1')}")
    return found


def _apply_array(value: list[object], schema: Mapping[str, Any], pointer: str) -> list[Violation]:
    found: list[Violation] = []
    if len(value) < schema.get("minItems", 0):
        found.append(Violation(pointer, f"has fewer than {schema['minItems']} items"))
    if schema.get("uniqueItems", False) and any(
        _same(item, other) for i, item in enumerate(value) for other in value[:i]
    ):
        found.append(Violation(pointer, "has the same item twice"))
    if "contains" in schema and all(_apply(item, schema["contains"], pointer) for item in value):
        found.append(Violation(pointer, "has no item the schema asks it to contain"))
    if "items" in schema:
        for index, item in enumerate(value):
            found += _apply(item, schema["items"], f"{pointer}/{index}")
    return found


def _same(a: object, b: object) -> bool:
    """JSON equality: unlike Python's, true is not 1."""
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_same(a[key], b[key]) for key in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(map(_same, a, b))
    return a == b
