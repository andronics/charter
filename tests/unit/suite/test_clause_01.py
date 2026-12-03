"""Clause 1: the scope record exists and each setup entry names a function of the module."""

import pytest

from tests.unit.suite.builder import CONFIG, FILES, PACKAGE, PYPROJECT, RECORD
from tests.unit.suite.harness import passes, violates

ENTRY = f'"{PACKAGE}.config:resolve"'


def with_setup(reference: str) -> str:
    return FILES[PYPROJECT].replace(f"{PACKAGE}.config:resolve", reference)


def and_setup(reference: str) -> str:
    """Beside the real entry, so that clause 4 still has its exemption."""
    return FILES[PYPROJECT].replace(ENTRY, f'{ENTRY}, "{reference}"')


def test_a_missing_record_is_found() -> None:
    violates(1, {RECORD: None}, f"{RECORD}:1: clause 1: no such file")


def test_a_directory_is_not_a_record() -> None:
    violates(1, {RECORD: None, f"{RECORD}/inside.md": ""}, "no such file")


@pytest.mark.parametrize(
    ("reference", "fragment"),
    [
        (f"{PACKAGE}.config:missing", "has no attribute 'missing'"),
        (f"{PACKAGE}.nowhere:resolve", "cannot import"),
        (f"{PACKAGE}.config", "a setup function is named"),
        (f"{PACKAGE}.config:Config", "not a function"),
    ],
    ids=["attribute", "module", "form", "class"],
)
def test_a_setup_entry_that_names_no_function_is_found(reference: str, fragment: str) -> None:
    violates(1, {PYPROJECT: and_setup(reference)}, fragment)


def test_a_module_with_no_setup_functions_passes() -> None:
    pure = FILES[CONFIG].replace("os.environ if environ is None else environ", "environ or {}")
    passes({PYPROJECT: FILES[PYPROJECT].replace(f"setup = [{ENTRY}]\n", ""), CONFIG: pure})


def test_a_setup_function_re_exported_by_the_package_passes() -> None:
    passes({PYPROJECT: with_setup(f"{PACKAGE}:resolve")})
