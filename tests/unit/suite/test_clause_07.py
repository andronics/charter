"""Clause 7, source half: nothing is released in `__del__` or an exit hook."""

import pytest

from tests.unit.suite.builder import CONFIG, FILES, INIT, PACKAGE, SUITE
from tests.unit.suite.harness import passes, violates

MAIN = f"src/{PACKAGE}/__main__.py"
# A module nothing imports: it is read, never run.
OTHER = f"src/{PACKAGE}/other.py"


def added(source: str, path: str = INIT) -> dict[str, str | None]:
    return {path: FILES.get(path, "") + "\n\n" + source}


RELEASE = "def _release(self: object) -> None:\n    pass\n\n\n"


@pytest.mark.parametrize(
    "source",
    [
        "class Held:\n    def __del__(self) -> None:\n        pass\n",
        "class Held:\n    async def __del__(self) -> None:\n        pass\n",
        RELEASE + "class Held:\n    pass\n\n\nHeld.__del__ = _release\n",
        RELEASE + "class Held:\n    __del__ = _release\n",
        RELEASE + "class Held:\n    pass\n\n\nsetattr(Held, '__del__', _release)\n",
        "import builtins\n\n\nbuiltins.setattr(object, '__del__', None)\n",
        "from builtins import setattr as put\n\n\nput(object, '__del__', None)\n",
        RELEASE + "Held = type('Held', (), dict(__del__=_release))\n",
        "def make() -> None:\n    class Held:\n        def __del__(s) -> None:\n            pass\n",
        "class Held:\n    from os import close as __del__\n",
    ],
    ids=[
        "def",
        "async-def",
        "attribute-assignment",
        "class-body-name",
        "setattr",
        "builtins-setattr",
        "aliased-setattr",
        "keyword",
        "nested",
        "import-alias",
    ],
)
def test_a_finalizer_is_found(source: str) -> None:
    violates(7, {OTHER: source}, "__del__")


@pytest.mark.parametrize(
    "source",
    [
        "import atexit\n",
        "import atexit as hooks\n",
        "import os, atexit\n",
        "from atexit import register\n",
        "from atexit import *\n",
        "def close() -> None:\n    import atexit\n",
        "from typing import TYPE_CHECKING\n\nif TYPE_CHECKING:\n    import atexit\n",
        "hooks = __import__('atexit')\n",
        "import importlib\n\nhooks = importlib.import_module('atexit')\n",
        "import importlib\n\nhooks = importlib.import_module(name='atexit')\n",
        "hooks = __import__(name='atexit')\n",
        "import importlib\n\nhooks = importlib.__import__('atexit')\n",
    ],
    ids=[
        "import",
        "alias",
        "second-name",
        "from",
        "star",
        "deferred",
        "type-checking",
        "dunder-import",
        "import-module",
        "import-module-keyword",
        "dunder-import-keyword",
        "importlib-dunder-import",
    ],
)
def test_an_import_of_atexit_is_found(source: str) -> None:
    violates(7, {OTHER: source}, "atexit")


def test_a_setup_function_is_not_exempt_from_atexit() -> None:
    body = FILES[CONFIG].replace(
        "    source = os.environ", "    import atexit\n\n    source = os.environ"
    )
    violates(7, {CONFIG: body}, "config.py:12: clause 7: imports atexit")


def test_a_setup_function_is_not_exempt_from_del() -> None:
    body = FILES[CONFIG].replace(
        "    source = os.environ", "    Config.__del__ = len\n    source = os.environ"
    )
    violates(7, {CONFIG: body}, "config.py:12: clause 7: `__del__`")


def test_main_is_read() -> None:
    violates(7, {MAIN: "import atexit\n"}, "__main__.py:1: clause 7")


def test_a_finding_names_the_line_of_each_place() -> None:
    source = "x = 1\n\nclass C:\n    def __del__(self): pass\n"
    violates(7, {OTHER: source}, "other.py:4: clause 7")


@pytest.mark.parametrize(
    "source",
    [
        '"""This class has no __del__, and never imports atexit."""\n',
        "WORDS = ('__del__', 'atexit')\n",
        "unused = getattr(object, '__del__', None)\n",
        "class Held:\n    def __delattr__(self, name: str) -> None:\n        pass\n",
        "held = {}\nheld['__del__'] = 1\ndel held\n",
        "def setattr(*args: object) -> None:\n    pass\n\n\nsetattr(object, '__del__', None)\n",
        "from . import config as atexit\n",
        "from .atexit import register\n",
        "from typing import TYPE_CHECKING\n\nif TYPE_CHECKING:\n    import atexit_like\n",
    ],
    ids=[
        "docstring",
        "strings",
        "getattr",
        "delattr",
        "del-statement",
        "local-setattr",
        "own-name-atexit",
        "own-module-atexit",
        "similar-name",
    ],
)
def test_what_only_looks_like_a_finalizer_or_exit_hook_passes(source: str) -> None:
    passes({OTHER: source})


def test_the_claimants_own_suite_is_not_bound() -> None:
    passes(added("import atexit\n", SUITE))


def test_known_gap_weakref_finalize_releases_at_collection_or_exit_and_passes() -> None:
    passes({OTHER: "import weakref\n\n\nweakref.finalize(object, len)\n"})


def test_known_gap_a_signal_handler_can_release_on_exit_and_passes() -> None:
    passes({OTHER: "import signal\n\nsignal.signal(signal.SIGTERM, signal.SIG_DFL)\n"})


@pytest.mark.parametrize(
    "source",
    [
        "NAME = '__' + 'del__'\nsetattr(object, NAME, None)\n",
        "Held = type('Held', (), {'__del__': len})\n",
        "type.__setattr__(object, '__del__', len)\n",
    ],
    ids=["computed", "namespace-dict", "dunder-setattr"],
)
def test_known_gap_a_finalizer_named_only_in_a_string_passes_except_by_setattr(
    source: str,
) -> None:
    passes({OTHER: source})
