"""Clause 3: the installed version is three integers, at least 1.0.0, or exactly 0.0.0."""

from pathlib import Path

import pytest

from charter._discovery import find_project
from charter.suite.test_clause_03_versioning import check_version
from tests.unit.suite.builder import FILES, METADATA, PYPROJECT
from tests.unit.suite.harness import passes, violates

STATIC = 'version = "1.0.0"\n'


def versioned(installed: str, static: str | None = None) -> dict[str, str | None]:
    """The claimant installed at `installed`; pyproject says `static`, the same by default."""
    line = f'version = "{installed if static is None else static}"\n'
    return {
        METADATA: FILES[METADATA].replace("Version: 1.0.0", f"Version: {installed}"),
        PYPROJECT: FILES[PYPROJECT].replace(STATIC, line),
    }


def dynamic(installed: str) -> dict[str, str | None]:
    patch = versioned(installed)
    patch[PYPROJECT] = FILES[PYPROJECT].replace(STATIC, 'dynamic = ["version"]\n')
    return patch


@pytest.mark.parametrize(
    "version",
    ["0.9.0", "0.1.0", "0.0.1", "0.0.0.dev1", "0.0.0rc1", "0.0.0+local"],
)
def test_a_version_below_1_0_0_is_found(version: str) -> None:
    violates(3, versioned(version), f"'{version}' is below 1.0.0")


@pytest.mark.parametrize(
    "version", ["1.0", "1", "1.0.0.0", "2.0.0.1", "1!1.0.0", "1.0.x", "1.0.0-nope"]
)
def test_a_version_that_is_not_three_integers_is_found(version: str) -> None:
    violates(3, versioned(version), f"'{version}' is not SemVer")


@pytest.mark.parametrize(
    "version",
    [
        "0.0.0",
        "1.0.0",
        "12.3.45",
        "1.2.3rc1",
        "1.2.3a1",
        "1.2.3.post2",
        "1.2.3.dev4",
        "1.2.3+local.7",
        "1.2.3rc1.post1.dev2+g1",
    ],
)
def test_a_version_of_three_integers_passes(version: str) -> None:
    passes(versioned(version))


def test_a_dynamic_version_is_read_from_the_installed_metadata() -> None:
    passes(dynamic("1.2.1.dev3+gabc"))
    violates(3, dynamic("0.9.0"), "'0.9.0'")


@pytest.mark.parametrize(
    ("installed", "static"),
    [("1.0.0", "1.0.1"), ("1.0.0", "1.0"), ("1.0.0", "1.0.0rc1"), ("1.0.0", "0.0.0")],
)
def test_a_static_version_that_differs_from_the_installed_one_is_found(
    installed: str, static: str
) -> None:
    violates(3, versioned(installed, static), f"is '{static}' but the installed")


def test_two_spellings_of_one_version_are_equal() -> None:
    # A build backend writes the normalised spelling into the metadata.
    passes(versioned("1.0.0rc1", "1.0.0-RC.1"))


def test_a_distribution_with_no_version_is_found() -> None:
    patch = {METADATA: FILES[METADATA].replace("Version: 1.0.0\n", "")}
    violates(3, patch, "no version")


def test_the_kit_meets_its_own_clause() -> None:
    root = Path(__file__).parents[3]
    assert not check_version(root, find_project(root))
