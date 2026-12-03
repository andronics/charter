"""The rules every shared module meets, and the tests that prove a module conforms"""

from importlib.metadata import PackageNotFoundError, metadata, version

from charter._discovery import Project
from charter._errors import CharterError
from charter._manifest import Manifest

try:
    __version__ = version("charter")
    # pyproject.toml's description, read rather than repeated as a literal ruff would have to wrap.
    __description__ = metadata("charter")["Summary"]
except PackageNotFoundError:  # pragma: no cover - a source tree that was never installed
    __version__ = "0+unknown"
    __description__ = ""

__all__ = ["CharterError", "Manifest", "Project"]
