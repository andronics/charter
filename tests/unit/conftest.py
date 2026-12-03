"""Fake installed distributions: hand-written .dist-info directories on sys.path.

`importlib.metadata` reads them as it reads real ones, so no test builds, installs or downloads
anything.
"""

import importlib
import sys
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path

import pytest

Install = Callable[..., Path]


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
    ) -> Path:
        site = tmp_path / "site" / name
        info = site / f"{name.replace('-', '_')}-1.0.0.dist-info"
        info.mkdir(parents=True)
        (info / "METADATA").write_text(f"Metadata-Version: 2.1\nName: {name}\nVersion: 1.0.0\n")
        if suites:
            lines = "".join(f"{key} = {value}\n" for key, value in suites.items())
            (info / "entry_points.txt").write_text(f"[charter.suites]\n{lines}")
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
