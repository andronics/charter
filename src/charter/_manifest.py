"""Find the claimant's root, and read, validate and contain its [tool.charter] table."""

import json
import tomllib
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path
from typing import Any

from charter._errors import CharterError, InvalidError, NotFoundError
from charter._schema import violations


@dataclass(frozen=True)
class Manifest:
    """A claimant's validated [tool.charter] table."""

    contracts: tuple[str, ...]
    record: str | None
    setup: tuple[str, ...] = ()


def find_root(start: Path) -> Path:
    """The nearest directory, from `start` up, that holds a pyproject.toml."""
    start = start.resolve()
    for directory in (start, *start.parents):
        if (directory / "pyproject.toml").is_file():
            return directory
    raise NotFoundError(
        f"project root: no pyproject.toml in {start} or above",
        hint="run from inside the project",
    )


def read_pyproject(root: Path) -> dict[str, Any]:
    path = root / "pyproject.toml"
    try:
        with path.open("rb") as file:
            return tomllib.load(file)
    except OSError as error:
        raise CharterError(f"{path}: cannot be read: {error.strerror or error}") from error
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as error:
        raise InvalidError(f"{path}: not valid TOML: {error}") from error


def read_manifest(root: Path) -> Manifest:
    path = root / "pyproject.toml"
    tool = read_pyproject(root).get("tool")
    if not isinstance(tool, dict) or "charter" not in tool:
        raise InvalidError(
            f"{path}: no [tool.charter] table", hint="add one that names what the project claims"
        )
    table = tool["charter"]
    schema = json.loads(files("charter").joinpath("manifest-v1.schema.json").read_bytes())
    found = violations(table, schema)
    if found:
        why = "; ".join(f"{v.pointer or '(the table)'}: {v.message}" for v in found)
        raise InvalidError(f"{path}: [tool.charter]: {why}")
    record = table.get("record")
    if record is not None:
        _contain(record, root)
    return Manifest(
        contracts=tuple(table["contracts"]),
        record=record,
        setup=tuple(table.get("setup", ())),
    )


def _contain(record: str, root: Path) -> None:
    """The schema can't see `..` or a symlink, so the path is resolved and checked here."""
    root = root.resolve()
    try:
        target = (root / record).resolve()
    except (OSError, ValueError) as error:
        raise InvalidError(f"record {record!r}: not a usable path: {error}") from error
    if target == root or not target.is_relative_to(root):
        raise InvalidError(
            f"record {record!r}: not a path inside {root}",
            hint="keep the scope record in the repository",
        )
