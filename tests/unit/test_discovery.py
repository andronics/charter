import sys
from pathlib import Path

import pytest

import charter
from charter._discovery import find_project, find_suites
from charter._errors import ConflictError, InvalidError, NotFoundError
from tests.unit.conftest import Install

RAISES = "raise RuntimeError('imported')\n"


def test_a_suite_is_found_without_being_imported(install: Install) -> None:
    site = install(
        "definer",
        suites={"demo-v1": "demo_definer.suite"},
        modules={"demo_definer/__init__.py": "", "demo_definer/suite/__init__.py": RAISES},
    )
    assert find_suites(("demo-v1",)) == {"demo-v1": site / "demo_definer" / "suite"}
    assert "demo_definer" in sys.modules
    assert "demo_definer.suite" not in sys.modules


def test_the_kits_own_suite_is_found() -> None:
    assert find_suites(("charter-v1",)) == {"charter-v1": Path(charter.__file__).parent / "suite"}


def test_suites_keep_the_order_they_were_claimed_in(install: Install) -> None:
    install(
        "definer",
        suites={"b-v1": "suite_b", "a-v1": "suite_a"},
        modules={"suite_a/__init__.py": "", "suite_b/__init__.py": ""},
    )
    assert list(find_suites(("b-v1", "a-v1"))) == ["b-v1", "a-v1"]


def test_a_claim_nobody_offers_is_not_found() -> None:
    with pytest.raises(NotFoundError, match="absent-v1") as raised:
        find_suites(("absent-v1",))
    assert raised.value.hint


def test_two_distributions_offering_one_suite_conflict(install: Install) -> None:
    install("first", suites={"demo-v1": "first_suite"})
    install("second", suites={"demo-v1": "second_suite"})
    with pytest.raises(ConflictError, match=r"demo-v1: .*first, second"):
        find_suites(("demo-v1",))


@pytest.mark.parametrize(
    "value", ["pkg:attribute", "pkg.module", "not a name", "pkg..sub", ".relative"]
)
def test_an_entry_point_that_is_not_a_package_is_invalid(install: Install, value: str) -> None:
    install(
        "definer",
        suites={"demo-v1": value},
        modules={"pkg/__init__.py": "attribute = 1\n", "pkg/module.py": ""},
    )
    with pytest.raises(InvalidError, match="demo-v1"):
        find_suites(("demo-v1",))


def test_a_suite_spread_over_two_directories_is_invalid(install: Install) -> None:
    install("definer", suites={"demo-v1": "spread"}, modules={"spread/test_a.py": ""})
    install("other", modules={"spread/test_b.py": ""})
    with pytest.raises(InvalidError, match="one directory"):
        find_suites(("demo-v1",))


@pytest.mark.parametrize("value", ["gone", "gone.suite", "pkg.gone", "pkg.module.suite"])
def test_a_suite_whose_package_is_missing_is_not_found(install: Install, value: str) -> None:
    install(
        "definer",
        suites={"demo-v1": value},
        modules={"pkg/__init__.py": "", "pkg/module.py": ""},
    )
    with pytest.raises(NotFoundError, match="demo-v1"):
        find_suites(("demo-v1",))


@pytest.mark.parametrize("source", [RAISES, "import a_module_nobody_has\n"])
def test_a_suites_parent_that_fails_to_import_is_a_failure(install: Install, source: str) -> None:
    install(
        "definer",
        suites={"demo-v1": "broken.suite"},
        modules={"broken/__init__.py": source, "broken/suite/__init__.py": ""},
    )
    with pytest.raises(charter.CharterError, match=r"demo-v1: .*broken") as raised:
        find_suites(("demo-v1",))
    assert raised.value.category == "failed"
    assert raised.value.__cause__ is not None


def claimant(root: Path, name: str) -> Path:
    (root / "pyproject.toml").write_text(f'[project]\nname = "{name}"\n')
    return root


@pytest.mark.parametrize("name", ["foo-bar", "Foo.Bar", "foo__-bar"])
def test_the_subject_is_the_normalised_project_name(
    install: Install, tmp_path: Path, name: str
) -> None:
    install("foo-bar", modules={"foo_bar/__init__.py": RAISES})
    project = find_project(claimant(tmp_path, name))
    assert project.package == "foo_bar"
    assert project.distribution.metadata["Name"] == "foo-bar"
    assert project.suite_packages == ()
    assert "foo_bar" not in sys.modules


def test_the_claimants_own_suites_are_listed(install: Install, tmp_path: Path) -> None:
    install("other", suites={"other-v1": "other_suite"})
    install(
        "mine",
        suites={"b-v1": "mine.suite_b", "a-v1": "mine.suite_a", "c-v1": "mine.suite_a"},
        modules={"mine/__init__.py": ""},
    )
    project = find_project(claimant(tmp_path, "mine"))
    assert project.suite_packages == ("mine.suite_a", "mine.suite_b")


@pytest.mark.parametrize("modules", [{}, {"lonely.py": ""}])
def test_a_missing_subject_package_is_not_found(
    install: Install, tmp_path: Path, modules: dict[str, str]
) -> None:
    install("lonely", modules=modules)
    with pytest.raises(NotFoundError, match="package 'lonely'") as raised:
        find_project(claimant(tmp_path, "lonely"))
    assert "uv sync" in (raised.value.hint or "")


def test_a_missing_distribution_is_not_found(install: Install, tmp_path: Path) -> None:
    install("something-else", modules={"uninstalled/__init__.py": ""})
    with pytest.raises(NotFoundError, match="distribution 'uninstalled'") as raised:
        find_project(claimant(tmp_path, "uninstalled"))
    assert "uv sync" in (raised.value.hint or "")


@pytest.mark.parametrize(
    "text", ["", "project = 1\n", "[project]\n", "[project]\nname = 1\n", '[project]\nname = ""\n']
)
def test_a_project_without_a_name_is_invalid(tmp_path: Path, text: str) -> None:
    (tmp_path / "pyproject.toml").write_text(text)
    with pytest.raises(InvalidError, match=r"\[project\] name"):
        find_project(tmp_path)


def test_the_project_type_is_exported() -> None:
    assert "Project" in charter.__all__
    assert charter.__all__ == ["CharterError", "Manifest", "Project"]


@pytest.mark.parametrize(
    "modules", [{"bare/mod.py": ""}, {"bare/__init__/keep": ""}], ids=["files", "odd"]
)
def test_a_namespace_directory_is_not_the_subject(
    install: Install, tmp_path: Path, modules: dict[str, str]
) -> None:
    # Any stray directory on sys.path, the working directory included, imports as one.
    install("bare", modules=modules)
    with pytest.raises(NotFoundError, match="package 'bare'"):
        find_project(claimant(tmp_path, "bare"))


@pytest.mark.parametrize("name", ["logging", "sys", "Secrets"])
def test_a_standard_library_name_is_not_the_subject(
    install: Install, tmp_path: Path, name: str
) -> None:
    # The standard library would answer for it, installed or not.
    install(name, modules={f"{name.lower()}/__init__.py": ""})
    with pytest.raises(NotFoundError, match=f"{name.lower()!r} is a standard library name"):
        find_project(claimant(tmp_path, name))


@pytest.mark.parametrize(
    "source",
    [
        "raise SystemExit(0)\n",
        "raise SystemExit(3)\n",
        "import pytest\npytest.skip('not here', allow_module_level=True)\n",
        "raise BaseException('stop')\n",
    ],
    ids=["exit-0", "exit-3", "pytest-skip", "base-exception"],
)
def test_a_suites_parent_cannot_end_or_skip_the_run(install: Install, source: str) -> None:
    install(
        "definer",
        suites={"demo-v1": "leaving.suite"},
        modules={"leaving/__init__.py": source, "leaving/suite/__init__.py": ""},
    )
    # BaseException, so that an escape fails this test instead of ending or skipping it.
    try:
        find_suites(("demo-v1",))
    except BaseException as error:
        caught = error
    assert isinstance(caught, charter.CharterError), repr(caught)
    assert caught.category == "failed"
    assert "leaving" in str(caught)
    assert caught.__cause__ is not None


def test_an_interrupt_while_importing_a_suites_parent_is_not_swallowed(install: Install) -> None:
    install(
        "definer",
        suites={"demo-v1": "stopped.suite"},
        modules={"stopped/__init__.py": "raise KeyboardInterrupt\n"},
    )
    with pytest.raises(KeyboardInterrupt):
        find_suites(("demo-v1",))
