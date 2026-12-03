"""Suites by entry point, the claimant's package, and the suites it publishes itself."""

import os
import re
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from importlib.metadata import (
    Distribution,
    EntryPoint,
    PackageNotFoundError,
    distribution,
    entry_points,
)
from importlib.util import find_spec
from pathlib import Path

from charter._errors import CharterError, ConflictError, InvalidError, NotFoundError, describe
from charter._manifest import read_pyproject
from charter._probe import probe_entries

GROUP = "charter.suites"
_HERE = Path(os.curdir)
_DOTTED_NAME = re.compile(r"[^\W\d]\w*(\.[^\W\d]\w*)*")


@dataclass(frozen=True)
class Project:
    """The claimant as installed: its distribution, import package and own suites."""

    distribution: Distribution
    package: str
    suite_packages: tuple[str, ...]


def find_suites(contracts: Iterable[str], root: Path = _HERE) -> dict[str, Path]:
    """The directory of each claimed suite, in the order claimed, importing none of them.

    A suite's parent packages are imported, in this process only once a new one, run in `root`,
    imported them and reported: an `os._exit` there would end the run with no verdict.
    """
    return {contract: _suite_directory(contract, _offer(contract), root) for contract in contracts}


def _offer(contract: str) -> EntryPoint:
    offers = list(entry_points(group=GROUP, name=contract))
    if not offers:
        raise NotFoundError(
            f"suite {contract}: no installed distribution offers it",
            hint="add the distribution that defines it to the dev dependencies, then run: uv sync",
        )
    if len(offers) > 1:
        names = ", ".join(sorted(offer.dist.name for offer in offers if offer.dist))
        raise ConflictError(
            f"suite {contract}: offered by more than one distribution: {names}",
            hint="uninstall all but one",
        )
    return offers[0]


def _suite_directory(contract: str, offer: EntryPoint, root: Path) -> Path:
    name = offer.value.strip()
    if not _DOTTED_NAME.fullmatch(name):
        raise InvalidError(f"suite {contract}: entry point {name!r} does not name a package")
    parent = name.rpartition(".")[0]
    refusal = probe_entries(root, [parent]).refusal() if parent else None
    if refusal is not None:
        raise CharterError(f"suite {contract}: the parent of {name} isn't imported: {refusal}")
    try:
        # Imports the suite's parents, but not the suite.
        spec = find_spec(name)
    except ModuleNotFoundError as error:
        # The suite or a parent being absent differs from a parent importing something absent.
        if error.name and f"{name}.".startswith(f"{error.name}."):
            raise NotFoundError(f"suite {contract}: no package {name!r}") from error
        why = f"suite {contract}: importing the parent of {name}: {describe(error)}"
        raise CharterError(why) from error
    except KeyboardInterrupt:
        raise
    except BaseException as error:
        # SystemExit(0) would look like a pass, and a pytest skip is a BaseException too.
        why = f"suite {contract}: importing the parent of {name}: {describe(error)}"
        raise CharterError(why) from error
    if spec is None:
        raise NotFoundError(f"suite {contract}: no package {name!r}")
    locations = list(spec.submodule_search_locations or ())
    if len(locations) != 1 or not Path(locations[0]).is_dir():
        raise InvalidError(f"suite {contract}: {name!r} is not a package in one directory")
    return Path(locations[0])


def find_project(root: Path) -> Project:
    """The package named by `[project] name`, found without importing it."""
    path = root / "pyproject.toml"
    table = read_pyproject(root).get("project")
    name = table.get("name") if isinstance(table, dict) else None
    if not isinstance(name, str) or not name:
        raise InvalidError(f"{path}: no [project] name")
    package = re.sub(r"[-_.]+", "_", name.lower())
    hint = "run: uv sync; the package's import name must match the project's name"
    if package in sys.stdlib_module_names:
        raise NotFoundError(
            f"subject: {package!r} is a standard library name",
            hint="rename the project and its package",
        )
    spec = find_spec(package)
    # A namespace package, such as a stray directory in the working directory, has no __init__.
    if (
        spec is None
        or spec.submodule_search_locations is None
        or not Path(spec.origin or "").name.startswith("__init__.")
    ):
        raise NotFoundError(f"subject: no installed package {package!r}", hint=hint)
    try:
        installed = distribution(name)
    except PackageNotFoundError as error:
        raise NotFoundError(f"subject: no installed distribution {name!r}", hint=hint) from error
    own = {point.value.strip() for point in installed.entry_points.select(group=GROUP)}
    return Project(distribution=installed, package=package, suite_packages=tuple(sorted(own)))
