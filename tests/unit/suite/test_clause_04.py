"""Clause 4: the environment is read only in the body of a setup function."""

import pytest

from tests.unit.suite.builder import CONFIG, FILES, PACKAGE, PYPROJECT
from tests.unit.suite.harness import passes, violates

# A module nothing imports unless the manifest lists a function of it.
OTHER = f"src/{PACKAGE}/other.py"
ENTRY = f'"{PACKAGE}.config:resolve"'
BODY = "    source = os.environ if environ is None else environ\n"


def listing(reference: str) -> str:
    """The manifest with this setup entry beside the claimant's own."""
    return FILES[PYPROJECT].replace(ENTRY, f'{ENTRY}, "{PACKAGE}.{reference}"')


@pytest.mark.parametrize(
    ("source", "name"),
    [
        ("import os\n\nHOME = os.environ['HOME']\n", "os.environ"),
        ("import os\n\nHOME = os.environ.get('HOME')\n", "os.environ"),
        ("import os\n\nos.environ['A'] = '1'\n", "os.environ"),
        ("import os\n\nHOME = os.getenv('HOME')\n", "os.getenv"),
        ("import os\n\nHOME = os.environb[b'HOME']\n", "os.environb"),
        ("import os\n\nHOME = os.getenvb(b'HOME')\n", "os.getenvb"),
        ("import os\n\nread = os.getenv\n", "os.getenv"),
        ("def read() -> object:\n    import os\n\n    return os.environ\n", "os.environ"),
        ("import os\n\n\nclass C:\n    home = os.getenv('HOME')\n", "os.getenv"),
        ("import os as system\n\nHOME = system.environ\n", "os.environ"),
        ("import os.path\n\nHOME = os.environ\n", "os.environ"),
        ("from os import environ\n", "os.environ"),
        ("from os import getenv as read\n", "os.getenv"),
        ("from os import environb\n", "os.environb"),
        ("from os import getenvb\n", "os.getenvb"),
        ("from os import *\n", "from os import *"),
        (
            "from typing import TYPE_CHECKING\n\nif TYPE_CHECKING:\n    from os import environ\n",
            "os.environ",
        ),
    ],
    ids=[
        "subscript",
        "get",
        "write",
        "getenv",
        "environb",
        "getenvb",
        "reference",
        "unlisted-function",
        "class-body",
        "module-alias",
        "submodule-import",
        "from-environ",
        "from-getenv-alias",
        "from-environb",
        "from-getenvb",
        "star",
        "type-checking",
    ],
)
def test_a_read_outside_a_setup_function_is_found(source: str, name: str) -> None:
    violates(4, {OTHER: source}, name)


def test_a_use_of_an_imported_name_is_found_where_it_is_used() -> None:
    source = "from os import environ as env\n\n\ndef read() -> object:\n    return env\n"
    violates(4, {OTHER: source}, "other.py:5: clause 4")


def test_a_use_after_a_star_import_is_found() -> None:
    violates(4, {OTHER: "from os import *\n\nHOME = getenv('HOME')\n"}, "other.py:3: clause 4")


@pytest.mark.parametrize(
    "source",
    [
        "import os\n\n\ndef load(environ: object = os.environ) -> None:\n    pass\n",
        "import os\n\n\ndef load(*, home: object = os.getenv('HOME')) -> None:\n    pass\n",
        (
            "import os\nfrom typing import Any\n\n\n"
            "def mark(value: object) -> Any:\n    return lambda function: function\n\n\n"
            "@mark(os.environ)\ndef load() -> None:\n    pass\n"
        ),
    ],
    ids=["default", "keyword-default", "decorator"],
)
def test_what_a_listed_function_runs_at_import_is_not_exempt(source: str) -> None:
    violates(4, {OTHER: source, PYPROJECT: listing("other:load")}, "other.py:")


def test_a_helper_a_setup_function_calls_is_not_exempt() -> None:
    source = (
        "import os\n\n\ndef _home() -> object:\n    return os.getenv('HOME')\n\n\n"
        "def load() -> object:\n    return _home()\n"
    )
    violates(4, {OTHER: source, PYPROJECT: listing("other:load")}, "other.py:5: clause 4")


@pytest.mark.parametrize(
    "body",
    [
        "    def read() -> object:\n        return os.getenv('A')\n\n",
        "    read = lambda: os.environ\n",
        "    class Source:\n        home = os.environb\n\n",
        "    from os import environ, getenvb\n",
        "    values = [os.environ[key] for key in ()]\n",
        "    def read(home: object = os.getenv('A')) -> None:\n        pass\n\n",
    ],
    ids=["closure", "lambda", "class", "from-import", "comprehension", "closure-default"],
)
def test_the_body_of_a_setup_function_is_exempt(body: str) -> None:
    passes({CONFIG: FILES[CONFIG].replace(BODY, body + BODY)})


@pytest.mark.parametrize(
    ("source", "reference"),
    [
        (
            "import os\n\n\nclass Settings:\n    def resolve(self) -> object:\n"
            "        return os.environ\n",
            "other:Settings.resolve",
        ),
        ("import os\n\n\nasync def load() -> object:\n    return os.environ\n", "other:load"),
    ],
    ids=["method", "async"],
)
def test_any_kind_of_listed_function_is_exempt(source: str, reference: str) -> None:
    passes({OTHER: source, PYPROJECT: listing(reference)})


@pytest.mark.parametrize(
    "source",
    [
        '"""Reads no os.environ and never calls os.getenv."""\n',
        "NAMES = ('os.environ', 'os.getenv')\n",
        "import os\n\nHERE = os.path.sep\n",
        "from os import path\n",
        "environ: dict[str, str] = {}\nHOME = environ.get('HOME')\n",
        "def read(os: object) -> object:\n    return os.environ  # type: ignore[attr-defined]\n",
        "from . import config as os\n\nHOME = os.environ\n",
    ],
    ids=["docstring", "strings", "other-os", "other-from", "own-name", "parameter", "own-module"],
)
def test_what_only_looks_like_a_read_passes(source: str) -> None:
    passes({OTHER: source})


def test_the_claimants_own_suite_is_not_bound() -> None:
    passes({f"src/{PACKAGE}/suite/helper.py": "import os\n\nHOME = os.environ\n"})


@pytest.mark.parametrize(
    "source",
    [
        "import os\n\nread = getattr(os, 'environ')\n",
        "import os.path\n\nHOME = os.path.expandvars('$HOME')\n",
        "import os.path\n\nHOME = os.path.expanduser('~')\n",
        "import os\n\nsystem = os\nHOME = system.environ\n",
        "import importlib\n\nHOME = importlib.import_module('os').environ\n",
    ],
    ids=["getattr", "expandvars", "expanduser", "assigned-alias", "imported-by-call"],
)
def test_known_gap_an_indirect_read_passes(source: str) -> None:
    passes({OTHER: source})
