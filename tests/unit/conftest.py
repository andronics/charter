"""Fake installed distributions: hand-written .dist-info directories on sys.path.

`importlib.metadata` reads them as it reads real ones, so no test builds, installs or downloads
anything. Claimants are a pyproject.toml, and files beside it, in tmp_path.
"""

import importlib
import json
import sys
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import pytest

from charter._cli import main

Install = Callable[..., Path]


@dataclass(frozen=True)
class Outcome:
    """What `python -m charter` returned and wrote."""

    code: int
    out: str
    err: str


Run = Callable[..., Outcome]


@pytest.fixture
def run(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> Run:
    """Run the command in-process from `root`, as `python -m charter *argv` would."""

    def call(root: Path, *argv: str) -> Outcome:
        monkeypatch.chdir(root)
        code = main(list(argv))
        captured = capsys.readouterr()
        return Outcome(code, captured.out, captured.err)

    return call


def claimant(
    root: Path,
    contracts: Sequence[str],
    *,
    name: str | None = None,
    record: str | None = None,
    files: Mapping[str, str] | None = None,
) -> Path:
    """Write a claimant: its pyproject.toml, with [tool.charter], and any other files."""
    text = f'[project]\nname = "{name}"\n' if name else ""
    text += f"[tool.charter]\ncontracts = {json.dumps(list(contracts))}\n"
    if record:
        text += f'record = "{record}"\n'
    root.mkdir(parents=True, exist_ok=True)
    (root / "pyproject.toml").write_text(text)
    for path, source in (files or {}).items():
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(source)
    return root


@pytest.fixture
def install(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Install]:
    """Install a distribution: its name, its charter.suites entry points and its files."""
    before = set(sys.modules)
    # A .pyc of one test's module must not answer for another's.
    monkeypatch.setattr(sys, "dont_write_bytecode", True)

    def make(
        name: str,
        suites: Mapping[str, str] | None = None,
        modules: Mapping[str, str] | None = None,
        plugins: Mapping[str, str] | None = None,
        under: str = "site",
    ) -> Path:
        """`plugins` are pytest11 entry points, which pytest loads unless told not to.

        `under` is the directory, below tmp_path, that holds each distribution's site directory.
        """
        site = tmp_path / under / name
        info = site / f"{name.replace('-', '_')}-1.0.0.dist-info"
        info.mkdir(parents=True)
        (info / "METADATA").write_text(f"Metadata-Version: 2.1\nName: {name}\nVersion: 1.0.0\n")
        groups = {"charter.suites": suites or {}, "pytest11": plugins or {}}
        text = "".join(
            f"[{group}]\n" + "".join(f"{key} = {value}\n" for key, value in points.items())
            for group, points in groups.items()
            if points
        )
        if text:
            (info / "entry_points.txt").write_text(text)
        for path, source in (modules or {}).items():
            target = site / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(source)
        monkeypatch.syspath_prepend(str(site))
        importlib.invalidate_caches()
        return site

    yield make
    for name in set(sys.modules) - before:
        del sys.modules[name]
