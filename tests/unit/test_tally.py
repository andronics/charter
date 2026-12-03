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
    isolated = pytest_args({}, Path(args[0]).parent)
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


def test_the_environment_is_restored_even_when_the_run_raises(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PYTEST_ADDOPTS", "-x")
    monkeypatch.delenv("PYTEST_PLUGINS", raising=False)
    with pytest.raises(RuntimeError), without_environment(("PYTEST_ADDOPTS", "PYTEST_PLUGINS")):
        assert "PYTEST_ADDOPTS" not in os.environ
        os.environ["PYTEST_PLUGINS"] = "set during the run"
        raise RuntimeError
    assert os.environ["PYTEST_ADDOPTS"] == "-x"
    assert "PYTEST_PLUGINS" not in os.environ
