"""The command line: flags, and an exit code for each category (decision 14)."""

import os
import subprocess
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import NoReturn, cast

import pytest

import charter
from charter import _cli
from tests.unit.conftest import Install, Run, claimant


def test_help_goes_to_stdout_and_exits_0(tmp_path: Path, run: Run) -> None:
    outcome = run(tmp_path, "--help")
    assert outcome.code == 0
    assert "usage: python -m charter" in outcome.out
    assert outcome.err == ""


def test_version_prints_the_kit_version(tmp_path: Path, run: Run) -> None:
    outcome = run(tmp_path, "--version")
    assert (outcome.code, outcome.out) == (0, f"charter {charter.__version__}\n")


@pytest.mark.parametrize("argv", [["--unknown"], ["tests"], ["-k", "name"]])
def test_any_other_flag_or_argument_exits_2(tmp_path: Path, run: Run, argv: list[str]) -> None:
    outcome = run(tmp_path, *argv)
    assert outcome.code == 2
    assert outcome.err.startswith("error: command line: ")
    assert "hint: " in outcome.err
    assert outcome.out == ""


def test_no_pyproject_exits_4(tmp_path: Path, run: Run, monkeypatch: pytest.MonkeyPatch) -> None:
    # Whatever lies above tmp_path on this machine must not answer.
    monkeypatch.setattr(Path, "is_file", lambda self: False)
    outcome = run(tmp_path)
    assert outcome.code == 4
    assert outcome.err.startswith("error: project root: no pyproject.toml in ")
    assert "hint: run from inside the project" in outcome.err


def test_no_manifest_exits_3(tmp_path: Path, run: Run) -> None:
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "x"\n')
    outcome = run(tmp_path)
    assert outcome.code == 3
    assert "no [tool.charter] table" in outcome.err


def test_an_unknown_suite_exits_4(tmp_path: Path, run: Run) -> None:
    assert run(claimant(tmp_path, ["absent-v1"])).code == 4


def test_a_suite_offered_twice_exits_5(install: Install, tmp_path: Path, run: Run) -> None:
    install("first", suites={"demo-v1": "first_suite"})
    install("second", suites={"demo-v1": "second_suite"})
    assert run(claimant(tmp_path, ["demo-v1"])).code == 5


@pytest.mark.parametrize(
    ("source", "code"),
    [("raise SystemExit(0)\n", 1), ("raise KeyboardInterrupt\n", 130)],
    ids=["exit-0", "interrupt"],
)
def test_a_suites_parent_that_ends_on_import(
    install: Install, tmp_path: Path, run: Run, source: str, code: int
) -> None:
    install(
        "definer",
        suites={"demo-v1": "leaving.suite"},
        modules={"leaving/__init__.py": source, "leaving/suite/__init__.py": ""},
    )
    assert run(claimant(tmp_path, ["demo-v1"])).code == code


@pytest.mark.parametrize("error", [RuntimeError("boom"), SystemExit(0)])
def test_an_unexpected_failure_exits_1(
    tmp_path: Path, run: Run, monkeypatch: pytest.MonkeyPatch, error: BaseException
) -> None:
    def fail(start: Path) -> Path:
        raise error

    monkeypatch.setattr(_cli, "find_root", fail)
    outcome = run(tmp_path)
    assert outcome.code == 1
    assert outcome.err.startswith(f"error: charter: unexpected {type(error).__name__}: ")
    assert "hint: report it" in outcome.err


def test_python_dash_m_charter_runs_the_command() -> None:
    done = subprocess.run(
        [sys.executable, "-m", "charter", "--version"], capture_output=True, text=True, check=False
    )
    assert (done.returncode, done.stdout) == (0, f"charter {charter.__version__}\n")


def test_a_run_with_assertions_stripped_is_refused(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text('[tool.charter]\ncontracts = ["demo-v1"]\n')
    done = subprocess.run(
        [sys.executable, "-O", "-m", "charter"],
        capture_output=True,
        text=True,
        check=False,
        cwd=tmp_path,
    )
    assert done.returncode == 1
    assert done.stderr.startswith("error: python: assertions are off (-O or PYTHONOPTIMIZE)")


@pytest.mark.parametrize("where", [".", "sub"])
def test_a_directory_beside_the_command_never_stands_in_for_an_installed_suite(
    install: Install, tmp_path: Path, where: str
) -> None:
    # python -m puts the working directory first on sys.path, ahead of every installed package.
    site = install(
        "definer",
        suites={"demo-v1": "demo_suite"},
        modules={
            "demo_suite/__init__.py": "",
            "demo_suite/test_a.py": "def test_a():\n    pass\n",
        },
    )
    root = claimant(
        tmp_path / "claimant",
        ["demo-v1"],
        files={
            f"{where}/demo_suite/__init__.py": "",
            f"{where}/demo_suite/test_a.py": "def test_a():\n    assert False, 'the stray'\n",
        },
    )
    done = subprocess.run(
        [sys.executable, "-m", "charter"],
        capture_output=True,
        text=True,
        check=False,
        cwd=root / where,
        env={**os.environ, "PYTHONPATH": str(site), "PYTHONDONTWRITEBYTECODE": "1"},
    )
    assert done.returncode == 0, done.stdout + done.stderr


class _Plugins:
    def __init__(self, plugins: list[object]) -> None:
        self.plugins = plugins

    def get_plugins(self) -> list[object]:
        return self.plugins


class _LegacyAsAClass:
    """As pytest 8.4.0 registers LegacyTmpdirPlugin: the class itself, not an instance."""

    @staticmethod
    @pytest.fixture
    def tmpdir() -> None:
        return None


class _AsAnInstance:
    @staticmethod
    @pytest.fixture
    def tmpdir_factory() -> None:
        return None


def test_fixtures_pytest_provides_are_found_on_classes_and_instances() -> None:
    config = cast(
        pytest.Config, SimpleNamespace(pluginmanager=_Plugins([_LegacyAsAClass, _AsAnInstance()]))
    )
    assert _cli._provided_by_pytest(config, skip=()) == {"tmpdir", "tmpdir_factory"}


class _Ended(Exception):
    pass


def _escape() -> int:
    raise SystemExit(0)


@pytest.mark.parametrize(
    ("command", "code"),
    [(lambda: 0, 0), (lambda: 5, 5), (_escape, 1), (lambda: 256, 1), (lambda: True, 1)],
    ids=["pass", "conflict", "escape", "out-of-range", "not-an-int"],
)
def test_the_process_ends_with_the_commands_code_or_1(
    monkeypatch: pytest.MonkeyPatch, command: Callable[[], int], code: int
) -> None:
    monkeypatch.setattr(os, "_exit", _never)
    with pytest.raises(SystemExit) as ended:
        _cli.leave(command)
    assert ended.value.code == code


def _never(status: int) -> NoReturn:
    raise AssertionError(f"os._exit({status}) with no thread left running")


def test_only_a_thread_left_running_ends_the_process_at_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ended: list[int] = []

    def end(status: int) -> NoReturn:
        ended.append(status)
        raise _Ended

    stop = threading.Event()
    left = threading.Thread(target=stop.wait)
    left.start()
    monkeypatch.setattr(os, "_exit", end)
    try:
        with pytest.raises(_Ended):
            _cli.leave(lambda: 5)
    finally:
        stop.set()
        left.join()
    assert ended == [5]


def test_exit_hooks_run_when_nothing_is_left_running(tmp_path: Path) -> None:
    script = (
        "import atexit\n"
        "atexit.register(print, 'the hook ran')\n"
        "from charter._cli import leave\n"
        "leave(lambda: 3)\n"
    )
    done = subprocess.run(  # noqa: S603 - this Python, the test's own script
        [sys.executable, "-c", script], capture_output=True, text=True, check=False, cwd=tmp_path
    )
    assert (done.returncode, done.stdout) == (3, "the hook ran\n"), done.stderr


@pytest.mark.parametrize(
    ("path", "kept"),
    [
        (["{cwd}", "/a", "{cwd}"], ["/a", "{cwd}"]),
        (["", "/a", "", ".", "./", "/b"], ["/a", "/b"]),
        (["/a", "src", "{cwd}"], ["/a", "src", "{cwd}"]),
    ],
    ids=["python-m", "empty-and-dot", "others-stay"],
)
def test_only_the_working_directory_the_command_added_is_taken_off(
    tmp_path: Path, path: list[str], kept: list[str]
) -> None:
    entries = [entry.format(cwd=tmp_path) for entry in path]
    _cli.drop_inserted(entries, tmp_path)
    assert entries == [entry.format(cwd=tmp_path) for entry in kept]
