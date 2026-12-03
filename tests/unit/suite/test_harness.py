"""The builder and harness themselves: a harness that can't fail would prove nothing."""

from pathlib import Path

import pytest

import charter.suite
from tests.unit.suite.builder import FILES, INIT, PACKAGE, PYPROJECT, RECORD
from tests.unit.suite.harness import CHECKS, IMPORTING, passes, violates

ATEXIT = {INIT: FILES[INIT] + "\nimport atexit\n"}


def test_the_conforming_claimant_passes_every_check() -> None:
    passes({})
    for clause in IMPORTING:
        passes({}, clause)


def test_every_clause_module_of_the_suite_has_a_harness_entry() -> None:
    modules = Path(charter.suite.__path__[0]).glob("test_clause_*.py")
    assert {int(path.name.split("_")[2]) for path in modules} == set(CHECKS)


def test_a_violation_is_accepted() -> None:
    violates(7, ATEXIT, "atexit")


@pytest.mark.parametrize(
    ("clause", "patch", "fragment", "why"),
    [
        (7, {}, "atexit", "didn't report"),
        (7, ATEXIT, "__del__", "didn't report"),
        (1, ATEXIT, "atexit", "didn't report"),
        (7, {**ATEXIT, RECORD: None}, "atexit", "other clauses reported"),
    ],
    ids=["nothing-reported", "wrong-fragment", "wrong-clause", "second-clause-trips"],
)
def test_a_deliberately_wrong_violation_case_fails_the_harness(
    clause: int, patch: dict[str, str | None], fragment: str, why: str
) -> None:
    with pytest.raises(AssertionError, match=why):
        violates(clause, patch, fragment)


@pytest.mark.parametrize(
    "patch",
    [ATEXIT, {RECORD: None}, {PYPROJECT: FILES[PYPROJECT].replace(":resolve", ":missing")}],
    ids=["atexit", "no-record", "no-setup-function"],
)
def test_a_deliberately_wrong_passing_case_fails_the_harness(
    patch: dict[str, str | None],
) -> None:
    with pytest.raises(AssertionError, match="expected no findings"):
        passes(patch)


def test_each_build_is_imported_afresh() -> None:
    passes({})
    violates(7, ATEXIT, f"{PACKAGE}/__init__.py")
