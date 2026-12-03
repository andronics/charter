"""The interpreter and jsonschema must agree about manifests, valid and not."""

import copy
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import jsonschema  # type: ignore[import-untyped]  # dev-only oracle; no stubs in the lock
import pytest

from charter._schema import violations

SCHEMA = json.loads(
    (Path(__file__).parents[2] / "schema" / "manifest-v1.schema.json").read_text(encoding="utf-8")
)

CHARTER: dict[str, Any] = {"contracts": ["charter-v1"], "record": "docs/scope.md"}
ROLE: dict[str, Any] = {"contracts": ["config-v1"]}

# (what it shows, the instance, whether it is a manifest)
CORPUS: list[tuple[str, object, bool]] = [
    ("a charter claim", CHARTER, True),
    ("a role claim alone", ROLE, True),
    (
        "both, with setup",
        {**CHARTER, "contracts": ["charter-v1", "config-v1"], "setup": ["a"]},
        True,
    ),
    ("a later major and a dashed name", {**CHARTER, "contracts": ["a-b2-v10", "charter-v2"]}, True),
    ("empty setup", {**ROLE, "setup": []}, True),
    ("not a table", "contracts", False),
    ("an array", [], False),
    ("no claim", {}, False),
    ("a record and no claim", {"record": "scope.md"}, False),
    ("an empty claim", {"contracts": []}, False),
    ("a claim that is a string", {"contracts": "charter-v1", "record": "r"}, False),
    ("a claim that is a string, no record", {"contracts": "config-v1"}, False),
    ("a claim twice", {"contracts": ["config-v1", "config-v1"]}, False),
    ("a claim that is a number", {"contracts": [1], "record": "r"}, False),
    ("a claim that is a number, no record", {"contracts": [1]}, False),
    ("a claim that is a table, no record", {"contracts": {}}, False),
    ("no version", {"contracts": ["config"]}, False),
    ("version zero", {"contracts": ["config-v0"]}, False),
    ("capitals", {"contracts": ["Config-v1"]}, False),
    ("text before", {"contracts": ["x config-v1"]}, False),
    ("text after", {"contracts": ["config-v1x"]}, False),
    ("a charter claim without a record", {"contracts": ["charter-v1"]}, False),
    ("one of two needs a record", {"contracts": ["config-v1", "charter-v2"]}, False),
    ("an empty record", {**CHARTER, "record": ""}, False),
    ("an absolute record", {**CHARTER, "record": "/scope.md"}, False),
    ("a record that is a number", {**CHARTER, "record": 1}, False),
    ("setup that is a string", {**ROLE, "setup": "a:b"}, False),
    ("setup that is a number", {**ROLE, "setup": [1]}, False),
    ("an empty reference", {**ROLE, "setup": [""]}, False),
    ("a reference twice", {**ROLE, "setup": ["a:b", "a:b"]}, False),
    ("an unknown key", {**ROLE, "waivers": []}, False),
]

ASSERTIONS = {
    "type",
    "required",
    "minItems",
    "uniqueItems",
    "minLength",
    "pattern",
    "properties",
    "additionalProperties",
    "items",
    "contains",
    "if",
    "then",
}


def oracle(instance: object, schema: dict[str, Any]) -> bool:
    return bool(jsonschema.Draft202012Validator(schema).is_valid(instance))


def ours(instance: object, schema: dict[str, Any]) -> bool:
    return not violations(instance, schema)


def test_the_schema_satisfies_the_2020_12_meta_schema() -> None:
    jsonschema.Draft202012Validator.check_schema(SCHEMA)


@pytest.mark.parametrize(
    ("instance", "valid"), [case[1:] for case in CORPUS], ids=[case[0] for case in CORPUS]
)
def test_both_agree(instance: object, valid: bool) -> None:
    assert (ours(instance, SCHEMA), oracle(instance, SCHEMA)) == (valid, valid)


def test_the_one_known_disagreement() -> None:
    # jsonschema's $ matches before a trailing newline. If this fails, it was fixed upstream.
    manifest = {**CHARTER, "contracts": ["charter-v1\n"]}
    assert (ours(manifest, SCHEMA), oracle(manifest, SCHEMA)) == (False, True)


@pytest.mark.parametrize("contracts", ["config-v1", {}, 1, [1], [["charter-v1"]]])
def test_a_malformed_claim_is_not_also_asked_for_a_record(contracts: object) -> None:
    manifest = {"contracts": contracts}
    assert not any("record" in v.message for v in violations(manifest, SCHEMA))
    errors = jsonschema.Draft202012Validator(SCHEMA).iter_errors(manifest)
    assert not any("record" in error.message for error in errors)


def keywords(node: dict[str, Any], path: tuple[str, ...] = ()) -> Iterator[tuple[str, ...]]:
    """The path of every keyword that can change a verdict."""
    for key, value in node.items():
        if key in ASSERTIONS:
            yield (*path, key)
        if key == "properties":
            for name, sub in value.items():
                yield from keywords(sub, (*path, key, name))
        elif key in {"items", "contains", "if", "then"}:
            yield from keywords(value, (*path, key))


def without(path: tuple[str, ...]) -> dict[str, Any]:
    weakened = copy.deepcopy(SCHEMA)
    node = weakened
    for step in path[:-1]:
        node = node[step]
    del node[path[-1]]
    return dict(weakened)


# The verdict never depends on these, each being covered by another keyword: they only keep `then`
# from adding a "'record' is required" to a manifest that is already wrong in another way.
ERRORS_ONLY = {
    ("if", "required"),
    ("if", "properties", "contracts", "type"),
    ("if", "properties", "contracts", "contains", "type"),
}


@pytest.mark.parametrize("path", list(keywords(SCHEMA)), ids="/".join)
def test_removing_a_keyword_changes_some_result(path: tuple[str, ...]) -> None:
    # A keyword nothing in the corpus depends on could be dropped, or misread, unseen.
    schema = without(path)
    verdicts = [name for name, instance, valid in CORPUS if ours(instance, schema) != valid]
    errors = [
        name
        for name, instance, _ in CORPUS
        if violations(instance, schema) != violations(instance, SCHEMA)
    ]
    assert errors
    assert bool(verdicts) is (path not in ERRORS_ONLY)
