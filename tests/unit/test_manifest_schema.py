"""The manifest schema itself, judged by jsonschema, and the copy the wheel ships."""

import json
from importlib.resources import files
from pathlib import Path
from typing import Any

import jsonschema  # type: ignore[import-untyped]  # dev-only oracle; no stubs in the lock
import pytest

CANONICAL = Path(__file__).parents[2] / "schema" / "manifest-v1.schema.json"
SCHEMA = json.loads(CANONICAL.read_text(encoding="utf-8"))


def accepts(manifest: dict[str, Any]) -> bool:
    return bool(jsonschema.Draft202012Validator(SCHEMA).is_valid(manifest))


def test_the_shipped_schema_is_byte_identical_to_the_canonical_one() -> None:
    assert files("charter").joinpath("manifest-v1.schema.json").read_bytes() == (
        CANONICAL.read_bytes()
    )


def test_a_role_only_claim_needs_no_record() -> None:
    assert accepts({"contracts": ["config-v1"]})


@pytest.mark.parametrize("claim", [["charter-v1"], ["config-v1", "charter-v2"]])
def test_a_charter_claim_needs_a_record(claim: list[str]) -> None:
    assert not accepts({"contracts": claim})
    assert accepts({"contracts": claim, "record": "docs/design/0001-scope.md"})


def test_an_empty_claim_is_rejected() -> None:
    assert not accepts({"contracts": []})
    assert not accepts({"contracts": [], "record": "scope.md"})
