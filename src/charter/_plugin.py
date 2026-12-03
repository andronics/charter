"""The fixtures every suite may ask for, defined at module level (design record 0002, V5)."""

import importlib
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType

import pytest

from charter._discovery import Project, find_project
from charter._errors import CharterError
from charter._manifest import Manifest

# A claimant's fixtures module may not define these: it would replace what the runner resolved.
RESERVED = frozenset({"project_root", "manifest", "project", "subject"})


@dataclass
class Run:
    """What the runner resolved before pytest started, and what a fixture found during it."""

    root: Path
    manifest: Manifest
    project: Project | None = None
    # A CharterError from finding the project lazily: the command exits with its category.
    error: CharterError | None = None
    # Why the run was refused once pytest's plugins were known: no test ran.
    refusal: CharterError | None = None


RUN = pytest.StashKey[Run]()


class Resolved:
    """Hands the runner's `Run` to the fixtures, through the session's config."""

    def __init__(self, run: Run) -> None:
        self.run = run

    def pytest_configure(self, config: pytest.Config) -> None:
        config.stash[RUN] = self.run


@pytest.fixture(scope="session")
def project_root(request: pytest.FixtureRequest) -> Path:
    return request.config.stash[RUN].root


@pytest.fixture(scope="session")
def manifest(request: pytest.FixtureRequest) -> Manifest:
    return request.config.stash[RUN].manifest


@pytest.fixture(scope="session")
def project(request: pytest.FixtureRequest) -> Project:
    run = request.config.stash[RUN]
    if run.project is None:
        # Found only now for a role-only claimant, which needn't be an installable package.
        try:
            run.project = find_project(run.root)
        except CharterError as error:
            run.error = error
            raise
    return run.project


@pytest.fixture(scope="session")
def subject(project: Project) -> ModuleType:
    # Imported here, not by the runner, so an import error fails a test with its traceback.
    try:
        return importlib.import_module(project.package)
    except KeyboardInterrupt:
        raise
    except BaseException as error:
        # pytest.exit or a skip on import would end or skip the run instead of failing a test.
        raise CharterError(
            f"subject: importing {project.package}: {type(error).__name__}: {error}"
        ) from error
