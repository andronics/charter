"""The rules every shared module meets, and the tests that prove a module conforms"""

from importlib.metadata import PackageNotFoundError, metadata, version

try:
    __version__ = version("module-contract")
    # pyproject.toml's description, read rather than repeated as a literal ruff would have to wrap.
    __description__ = metadata("module-contract")["Summary"]
except PackageNotFoundError:  # pragma: no cover - a source tree that was never installed
    __version__ = "0+unknown"
    __description__ = ""

__all__ = ["__description__", "__version__"]
