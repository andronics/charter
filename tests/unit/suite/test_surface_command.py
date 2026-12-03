"""`python -m charter.suite.surface`: writes the snapshot clause 2 compares the package with."""

import sys
from pathlib import Path

import pytest

from charter.suite import surface
from tests.unit.suite.builder import FILES, INIT, PACKAGE, SNAPSHOT, built
from tests.unit.suite.harness import passes

ALL = '__all__ = ["Config", "DemoError", "InvalidError", "greet", "resolve"]'


def write(
    root: Path, capsys: pytest.CaptureFixture[str], *argv: str, cwd: Path | None = None
) -> tuple[int, str, str]:
    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.chdir(cwd or root)
        code = surface.main(list(argv))
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def test_it_writes_what_the_conforming_claimant_commits(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with built(tmp_path, {SNAPSHOT: None}) as root:
        code, _, err = write(root, capsys, cwd=root / "docs" / "design")
        assert code == 0, err
        assert (root / SNAPSHOT).read_bytes() == FILES[SNAPSHOT].encode()
    assert err == f"charter: wrote {SNAPSHOT}: 5 exported names\n"


def test_after_writing_the_check_passes_again() -> None:
    added = FILES[INIT].replace(ALL, ALL[:-1] + ', "extra"]') + "\n\nextra = 1\n"
    snapshot = FILES[SNAPSHOT].replace(
        '  "greet"', '  "extra": {\n    "kind": "int"\n  },\n  "greet"'
    )
    passes({INIT: added, SNAPSHOT: snapshot})


def test_it_overwrites_a_stale_snapshot(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with built(tmp_path, {SNAPSHOT: "{}"}) as root:
        assert write(root, capsys)[0] == 0
        assert (root / SNAPSHOT).read_bytes() == FILES[SNAPSHOT].encode()


def test_it_refuses_a_dangling_name_and_writes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    patch = {SNAPSHOT: None, INIT: FILES[INIT].replace(ALL, ALL[:-1] + ', "gone"]')}
    with built(tmp_path, patch) as root:
        code, _, err = write(root, capsys)
        assert code == 1
        assert not (root / SNAPSHOT).exists()
    assert "error: surface: " in err
    assert "lists 'gone'" in err
    assert f"error: surface: {SNAPSHOT} not written" in err


def test_an_object_that_cant_be_read_writes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    hostile = "class _H:\n    @property\n    def __wrapped__(self):\n        raise SystemExit(0)\n"
    hostile += "\n    def __call__(self):\n        pass\n\n\ngreet = _H()\n"
    with built(tmp_path, {SNAPSHOT: None, INIT: FILES[INIT] + hostile}) as root:
        assert write(root, capsys)[0] == 1
        assert not (root / SNAPSHOT).exists()


@pytest.mark.parametrize(
    "source", ["raise SystemExit(0)\n", "import os\n\nVALUE = os.environ['UNSET_FOR_SURE_1234']\n"]
)
def test_a_package_that_fails_to_import_is_never_a_write(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], source: str
) -> None:
    with built(tmp_path, {SNAPSHOT: None, INIT: source}) as root:
        code, _, err = write(root, capsys)
        assert code == 1
        assert not (root / SNAPSHOT).exists()
    assert f"error: subject: importing {PACKAGE}:" in err


def test_an_argument_is_a_usage_error(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with built(tmp_path) as root:
        code, _, err = write(root, capsys, "--force")
    assert code == 2
    assert "error: command line: unrecognized arguments: --force" in err


def test_help_goes_to_stdout(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = write(tmp_path, capsys, "--help")
    assert code == 0
    assert out.startswith("usage: python -m charter.suite.surface")


def test_no_project_is_not_found(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, _, err = write(tmp_path, capsys)
    assert code == 4
    assert "error: project root: no pyproject.toml" in err


def test_sys_path_is_restored(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with built(tmp_path, {SNAPSHOT: None}) as root:
        before = list(sys.path)
        write(root, capsys)
        assert sys.path == before


def test_an_interrupt_exits_130(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def interrupted(cwd: Path) -> int:
        raise KeyboardInterrupt

    monkeypatch.setattr(surface, "_write", interrupted)
    assert write(tmp_path, capsys)[0] == 130


def test_an_unexpected_error_is_a_failure(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(cwd: Path) -> int:
        raise SystemExit(0)

    monkeypatch.setattr(surface, "_write", broken)
    code, _, err = write(tmp_path, capsys)
    assert code == 1
    assert "error: surface: unexpected SystemExit" in err


def test_it_finds_the_package_from_the_directory_that_holds_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with built(tmp_path, {SNAPSHOT: None}) as root, pytest.MonkeyPatch.context() as monkeypatch:
        # `python -m` put the working directory first; the install has it on sys.path as well.
        monkeypatch.syspath_prepend(str(root / "src"))
        code, _, err = write(root, capsys, cwd=root / "src")
    assert code == 0, err


def test_a_package_that_ends_its_process_on_import_is_never_imported_here(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    patch = {SNAPSHOT: None, f"src/{PACKAGE}/gone.py": "import os\n\nos._exit(0)\n"}
    with built(tmp_path, patch) as root:
        code, _, err = write(root, capsys)
        assert not (root / SNAPSHOT).exists()
    assert code == 1, err
    assert f"error: subject: {PACKAGE} isn't imported: importing every module ended before" in err
