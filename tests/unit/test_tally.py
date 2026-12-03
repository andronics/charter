"""The tally on its own, for what a run through the command can't provoke."""

import os
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from charter._cli import pytest_args, without_environment
from charter._tally import Tally

PASSES = "def test_a():\n    pass\n\ndef test_b():\n    pass\n"


@pytest.fixture(autouse=True)
def forget_modules(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Each test's suites share module names, so none may outlive its test."""
    before = set(sys.modules)
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    yield
    for name in set(sys.modules) - before:
        del sys.modules[name]


def suite_at(directory: Path) -> Path:
    directory.mkdir(parents=True)
    (directory / f"test_{directory.name}.py").write_text(PASSES)
    return directory


def pytest_run(tally: Tally, *args: str, plugins: tuple[object, ...] = ()) -> int:
    """pytest as the runner calls it, with `args` for directories and extra flags."""
    isolated = pytest_args({}, Path(args[0]).parent, Path.cwd())
    return int(pytest.main([*args, *isolated], plugins=[tally, *plugins]))


class DeselectB:
    def pytest_collection_modifyitems(
        self, config: pytest.Config, items: list[pytest.Item]
    ) -> None:
        kept = [item for item in items if not item.name.endswith("_b")]
        config.hook.pytest_deselected(items=[item for item in items if item not in kept])
        items[:] = kept


def test_a_deselected_test_fails_the_run(tmp_path: Path) -> None:
    directory = suite_at(tmp_path / "s")
    tally = Tally({"s-v1": directory})
    code = pytest_run(tally, str(directory), plugins=(DeselectB(),))
    assert code == 0
    assert any(r.endswith("test_b: deselected") for r in tally.verdict(code))


def test_collecting_only_fails_the_run(tmp_path: Path) -> None:
    directory = suite_at(tmp_path / "s")
    tally = Tally({"s-v1": directory})
    code = pytest_run(tally, str(directory), "--co")
    assert code == 0
    reasons = tally.verdict(code)
    assert [r.rsplit("::", 1)[1] for r in reasons] == [
        "test_a: no passing call",
        "test_b: no passing call",
    ]


def test_a_test_outside_every_claimed_suite_fails_the_run(tmp_path: Path) -> None:
    claimed = suite_at(tmp_path / "claimed")
    other = suite_at(tmp_path / "other")
    tally = Tally({"s-v1": claimed})
    code = pytest_run(tally, str(claimed), str(other))
    assert code == 0
    assert sum("outside every claimed suite" in r for r in tally.verdict(code)) == 2


def test_a_clean_run_has_no_reasons(tmp_path: Path) -> None:
    directory = suite_at(tmp_path / "s")
    tally = Tally({"s-v1": directory})
    code = pytest_run(tally, str(directory))
    assert (code, tally.verdict(code), tally.interrupted) == (0, [], False)


def test_an_exit_code_no_failed_test_explains_is_a_reason(tmp_path: Path) -> None:
    directory = suite_at(tmp_path / "s")
    tally = Tally({"s-v1": directory})
    pytest_run(tally, str(directory))
    assert tally.verdict(1) == ["pytest: exited 1"]


@pytest.mark.parametrize(
    ("source", "code"),
    [
        # A skip is no reason for pytest to exit 1, so one here has some other cause.
        ("import pytest\n\ndef test_t():\n    pytest.skip('no')\n", 1),
        # A failed test explains exit 1 and no other.
        ("def test_t():\n    assert False\n", 3),
    ],
    ids=["skip", "other-code"],
)
def test_an_exit_code_is_kept_beside_a_reason_that_does_not_explain_it(
    tmp_path: Path, source: str, code: int
) -> None:
    directory = tmp_path / "s"
    directory.mkdir()
    (directory / "test_kept.py").write_text(source)
    tally = Tally({"s-v1": directory})
    pytest_run(tally, str(directory))
    assert f"pytest: exited {code}" in tally.verdict(code)


def test_the_environment_is_restored_even_when_the_run_raises(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PYTEST_ADDOPTS", "-x")
    monkeypatch.delenv("PYTEST_PLUGINS", raising=False)
    names = ("PYTEST_ADDOPTS", "PYTEST_PLUGINS")
    with pytest.raises(RuntimeError), without_environment(os.environ, names):
        assert "PYTEST_ADDOPTS" not in os.environ
        os.environ["PYTEST_PLUGINS"] = "set during the run"
        raise RuntimeError
    assert os.environ["PYTEST_ADDOPTS"] == "-x"
    assert "PYTEST_PLUGINS" not in os.environ


def test_tests_with_one_node_id_in_two_suites_are_counted_apart(tmp_path: Path) -> None:
    first = tmp_path / "first"
    second = tmp_path / "second"
    for directory in (first, second):
        directory.mkdir()
        (directory / "__init__.py").write_text("")
    (first / "test_same.py").write_text("def test_t():\n    pass\n")
    (second / "test_same.py").write_text(
        "import pytest\n\ndef test_t():\n    pytest.exit('bye', returncode=0)\n"
    )
    root = tmp_path / "root"
    root.mkdir()
    tally = Tally({"a-v1": first, "b-v1": second})
    code = int(
        pytest.main([str(first), str(second), *pytest_args({}, root, Path.cwd())], plugins=[tally])
    )
    reasons = tally.verdict(code)
    assert "b-v1: test_same.py::test_t: no passing call" in reasons, reasons


def test_a_suite_in_the_claimants_own_virtual_environment_is_collected(tmp_path: Path) -> None:
    # Where `uv sync` puts it: under the root, below a .venv that pytest would otherwise skip.
    (tmp_path / ".venv").mkdir()
    (tmp_path / ".venv" / "pyvenv.cfg").write_text("home = /usr\n")
    directory = suite_at(tmp_path / ".venv" / "lib" / "site-packages" / "venv_suite")
    tally = Tally({"s-v1": directory})
    code = int(pytest.main(pytest_args({"s-v1": directory}, tmp_path, Path.cwd()), plugins=[tally]))
    assert (code, tally.verdict(code)) == (0, [])
    assert len(tally.passed) == 2


def test_pytests_arguments_are_relative_to_the_directory_given(tmp_path: Path) -> None:
    # Not to the process's: only main reads that.
    arguments = pytest_args({"s-v1": tmp_path / "suite"}, tmp_path, tmp_path / "deeper")
    assert arguments[0] == os.path.join("..", "suite")
    assert arguments[arguments.index("--rootdir") + 1] == ".."
