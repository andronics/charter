import re
from collections.abc import Callable
from pathlib import Path

import pytest

import charter
from charter._errors import InvalidError, NotFoundError
from charter._manifest import find_root, read_manifest

CLAIM = '[tool.charter]\ncontracts = ["charter-v1"]\n'


def claimant(root: Path, text: str) -> Path:
    root.mkdir(exist_ok=True)
    (root / "pyproject.toml").write_text(text, encoding="utf-8")
    return root


def test_the_root_is_the_nearest_directory_with_a_pyproject(tmp_path: Path) -> None:
    claimant(tmp_path, "")
    inner = claimant(tmp_path / "inner", "")
    (inner / "a" / "b").mkdir(parents=True)
    (tmp_path / "other").mkdir()
    assert find_root(inner / "a" / "b") == inner.resolve()
    assert find_root(inner) == inner.resolve()
    assert find_root(tmp_path / "other") == tmp_path.resolve()


def test_no_pyproject_anywhere_is_not_found(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Whatever lies above tmp_path on this machine must not answer.
    monkeypatch.setattr(Path, "is_file", lambda self: False)
    with pytest.raises(NotFoundError, match=r"no pyproject\.toml"):
        find_root(tmp_path)


def test_the_manifest_is_read(tmp_path: Path) -> None:
    root = claimant(tmp_path, CLAIM + 'record = "docs/scope.md"\nsetup = ["a.b:C.d"]\n')
    assert read_manifest(root) == charter.Manifest(
        contracts=("charter-v1",), record="docs/scope.md", setup=("a.b:C.d",)
    )


def test_a_role_claim_needs_neither_record_nor_setup(tmp_path: Path) -> None:
    root = claimant(tmp_path, '[tool.charter]\ncontracts = ["config-v1"]\n')
    assert read_manifest(root) == charter.Manifest(contracts=("config-v1",), record=None)


@pytest.mark.parametrize(
    ("text", "why"),
    [
        ("[tool.charter\n", "not valid TOML"),
        ('[project]\nname = "x"\n', r"no \[tool\.charter\]"),
        ("tool = 1\n", r"no \[tool\.charter\]"),
        ("[tool]\ncharter = 1\n", "is not of type object"),
        (CLAIM, "'record' is required"),
        (CLAIM + 'record = "/etc/passwd"\n', "/record: "),
        ('[tool.charter]\ncontracts = ["config"]\nextra = 1\n', "(?s)/contracts/0: .*/extra: "),
    ],
)
def test_a_bad_manifest_is_invalid(tmp_path: Path, text: str, why: str) -> None:
    with pytest.raises(InvalidError, match=why):
        read_manifest(claimant(tmp_path, text))


def test_a_pyproject_that_is_not_utf8_is_invalid(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_bytes(b"\xff")
    with pytest.raises(InvalidError, match="not valid TOML"):
        read_manifest(tmp_path)


def test_the_record_need_not_exist(tmp_path: Path) -> None:
    # Whether it does is clause 1's test, not the runner's.
    root = claimant(tmp_path, CLAIM + 'record = "docs/../not/there.md"\n')
    assert read_manifest(root).record == "docs/../not/there.md"


@pytest.mark.parametrize("record", ["../outside.md", "docs/../../outside.md", ".", "a\\u0000b"])
def test_a_record_outside_the_root_is_invalid(tmp_path: Path, record: str) -> None:
    root = claimant(tmp_path / "repo", CLAIM + f'record = "{record}"\n')
    with pytest.raises(InvalidError, match="record"):
        read_manifest(root)


def test_a_record_that_leaves_through_a_symlink_is_invalid(tmp_path: Path) -> None:
    root = claimant(tmp_path / "repo", CLAIM + 'record = "docs/scope.md"\n')
    (root / "docs").symlink_to(tmp_path)
    with pytest.raises(InvalidError, match="record"):
        read_manifest(root)


def test_a_symlink_that_stays_inside_is_allowed(tmp_path: Path) -> None:
    root = claimant(tmp_path / "repo", CLAIM + 'record = "link/scope.md"\n')
    (root / "docs").mkdir()
    (root / "link").symlink_to(root / "docs")
    # The root reached through a symlink is still the same root.
    (tmp_path / "alias").symlink_to(root)
    assert read_manifest(tmp_path / "alias").record == "link/scope.md"


def test_the_manifest_type_is_exported() -> None:
    assert "Manifest" in charter.__all__


@pytest.mark.parametrize("make", [lambda path: None, Path.mkdir], ids=["gone", "a-directory"])
def test_a_pyproject_that_cannot_be_read_is_a_failure_naming_it(
    tmp_path: Path, make: Callable[[Path], None]
) -> None:
    path = tmp_path / "pyproject.toml"
    make(path)
    with pytest.raises(charter.CharterError, match=re.escape(str(path))) as raised:
        read_manifest(tmp_path)
    assert raised.value.category == "failed"
    assert isinstance(raised.value.__cause__, OSError)
