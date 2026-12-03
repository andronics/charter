"""Clause 7: importing does nothing, and nothing is released in `__del__` or an exit hook."""

import importlib.util
import py_compile
import sys
import tempfile
import time
import warnings
from pathlib import Path

import pytest

from charter import _probe
from charter._discovery import find_project
from charter.suite import test_clause_07_lifecycle as clause_07
from charter.suite._source import project_sources
from tests.unit.suite.builder import CONFIG, DEPENDENCY, FILES, INIT, PACKAGE, SUITE, built
from tests.unit.suite.harness import findings, passes, violates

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


# The import half: every module but __main__ imported by a new, clean process.

SUB = f"src/{PACKAGE}/sub/__init__.py"
HELD = "import os\nimport sys\nimport weakref\n\n\nclass _Held:\n    pass\n\n\n_HELD = _Held()\n"


@pytest.mark.parametrize(
    ("source", "fragment"),
    [
        ("import sys\n\nsys.stdout.write('hello\\n')\n", "wrote to stdout: 'hello\\n'"),
        ("import sys\n\nsys.stderr.write('oops\\n')\n", "wrote to stderr: 'oops\\n'"),
        (
            "import warnings\n\nwarnings.warn('old', DeprecationWarning, stacklevel=1)\n",
            "importing demo_module.other warned DeprecationWarning",
        ),
        (
            "import threading\n\nthreading.Thread(target=threading.Event().wait, daemon=True)"
            ".start()\n",
            "importing demo_module.other started a thread",
        ),
        (
            "import threading\n\n_t = threading.Thread(target=len, args=((),))\n_t.start()\n"
            "_t.join()\n",
            "started a thread",
        ),
        (
            "import _thread\n\n_thread.start_new_thread(len, ((),))\n",
            "started a thread (_thread.start_new_thread)",
        ),
        (
            "import logging\n\ngetattr(logging.getLogger(), 'addHandler')(logging.NullHandler())\n",
            "changed the root logger",
        ),
        ("import logging\n\nlogging.root.level = 10\n", "changed the root logger"),
        ("import logging\n\nlogging.root.disabled = True\n", "changed the root logger"),
        (
            "import logging\n\nlogging.root.filters.append(logging.Filter('x'))\n",
            "changed the root logger",
        ),
        ("import logging\n\ngetattr(logging, 'basicConfig')()\n", "changed the root logger"),
        ("import io\nimport sys\n\nsys.stdout = io.StringIO()\n", "replaced sys.stdout"),
        ("raise SystemExit(0)\n", "importing demo_module.other raised SystemExit"),
        ("import sys\n\nsys.exit()\n", "raised SystemExit"),
        ("raise KeyboardInterrupt\n", "raised KeyboardInterrupt"),
        ("import os\n\nos._exit(0)\n", "ended before its report, exit code 0"),
        ("import os\n\nos.kill(os.getpid(), 9)\n", "ended before its report, exit code -9"),
        (HELD + "weakref.finalize(_HELD, sys.stdout.write, 'bye\\n')\n", "wrote to stdout: 'bye"),
        (HELD + "weakref.finalize(_HELD, os._exit, 3)\n", "the import exited 3"),
        (
            "import sys\n\nsys.stdout.write('charter-import-probe: [[\"x\", 1]]\\n')\n",
            "wrote to stdout",
        ),
    ],
    ids=[
        "stdout",
        "stderr",
        "warning",
        "live-thread",
        "joined-thread",
        "low-level-thread",
        "root-handler",
        "root-level",
        "root-disabled",
        "root-filter",
        "basic-config",
        "replaced-stdout",
        "system-exit",
        "sys-exit",
        "keyboard-interrupt",
        "os-exit",
        "killed",
        "exit-hook-output",
        "exit-hook-exit",
        "forged-report",
    ],
)
def test_what_importing_does_is_found(source: str, fragment: str) -> None:
    # Clause 5 may read the root logger where clause 7 sees it changed.
    violates(7, {OTHER: source}, fragment, also=(5,), imported=True)


def test_print_on_import_is_found_by_both_halves_of_the_suite() -> None:
    patch = {OTHER: "print('hello')\n"}
    violates(7, patch, "wrote to stdout: 'hello\\n'", also=(5,), imported=True)


def test_basic_config_on_import_is_found_by_both_halves_of_the_suite() -> None:
    source = "import logging\n\nlogging.basicConfig()\n"
    violates(7, {OTHER: source}, "changed the root logger", also=(5,), imported=True)


def test_a_submodule_init_the_package_never_imports_is_imported() -> None:
    violates(7, {SUB: "import sys\n\nsys.stderr.write('x')\n"}, "wrote to stderr", imported=True)
    violates(7, {SUB: "raise SystemExit(0)\n"}, "importing demo_module.sub raised", imported=True)


def test_the_environment_is_empty() -> None:
    source = "import os\n\nVALUE = os.environ['HOME']\n"
    # Clause 4 reads the source too; the import fails for want of the variable.
    violates(7, {OTHER: source}, "raised KeyError: 'HOME'", also=(4,), imported=True)


def test_a_finding_names_the_module_that_did_it() -> None:
    violates(7, {OTHER: "raise SystemExit(0)\n"}, "other.py:1: clause 7:", imported=True)


@pytest.mark.parametrize(
    "patch",
    [
        {},
        {MAIN: "import sys\n\nsys.stdout.write('only when run')\n"},
        {SUITE: FILES[SUITE] + "import sys\n\nsys.stdout.write('the suite is not bound')\n"},
        {OTHER: "import threading\n\n\ndef start() -> None:\n    threading.Thread().start()\n"},
        {OTHER: "import warnings\n\nwarnings.filterwarnings('ignore')\n"},
    ],
    ids=["conforming", "main", "own-suite", "thread-in-a-function", "known-gap-filters"],
)
def test_an_import_that_does_nothing_passes(patch: dict[str, str | None]) -> None:
    passes(patch, imported=True)


def test_a_thread_left_running_is_reported_without_waiting_for_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(_probe, "TIMEOUT", 30.0)
    source = "import threading\n\nthreading.Thread(target=threading.Event().wait).start()\n"
    started = time.monotonic()
    found = [str(f) for f in findings({OTHER: source}, imported=True)[7]]
    assert time.monotonic() - started < 15
    assert len(found) == 1, found
    assert "importing demo_module.other started a thread" in found[0]


@pytest.mark.parametrize(
    ("source", "fragment"),
    [
        ("import threading\n\nthreading.Event().wait()\n", "did not end within 2 s"),
        ("import os\n\nos._exit(0)\n", "ended before its report, exit code 0"),
    ],
    ids=["hang", "os-exit"],
)
def test_a_process_that_ends_without_its_report_names_the_module(
    monkeypatch: pytest.MonkeyPatch, source: str, fragment: str
) -> None:
    monkeypatch.setattr(_probe, "TIMEOUT", 2.0)
    patch = {OTHER: source, f"src/{PACKAGE}/zzz_after.py": ""}
    where = (
        f"other.py:1: clause 7: importing every module {fragment}, while importing {PACKAGE}.other"
    )
    violates(7, patch, where, imported=True)


def test_output_without_a_newline_does_not_hide_the_report() -> None:
    source = "import os\n\nos.write(1, b'partial')\n"
    found = [str(f) for f in findings({OTHER: source}, imported=True)[7]]
    assert len(found) == 1, found
    assert "wrote to stdout: 'partial'" in found[0]


def test_the_probe_takes_nothing_from_argv_and_leaves_stdin_empty() -> None:
    source = (
        "import sys\n\nif sys.argv[1:]:\n    raise ValueError(sys.argv)\n"
        "if sys.stdin.read():\n    raise ValueError('stdin')\n"
    )
    passes({OTHER: source}, imported=True)


def test_a_python_that_cannot_start_is_a_finding(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "executable", "/nonexistent/python")
    violates(7, {}, "no new Python process to import in", imported=True)


@pytest.mark.parametrize(
    ("report", "problems"),
    [
        ('[["demo_module", "raised"]]', [("demo_module", "raised")]),
        ("[]", []),
        ("{", None),
        ('{"a": 1}', None),
        ('[["demo_module", 1]]', None),
        ('[["demo_module"]]', None),
    ],
    ids=["pair", "empty", "not-json", "object", "not-a-string", "not-a-pair"],
)
def test_only_a_list_of_pairs_of_strings_is_a_report(
    report: str, problems: list[tuple[str, str]] | None
) -> None:
    assert _probe.problems(report) == problems


# A standard library module this platform lacks: msvcrt on Linux, posix on Windows.
FOREIGN = next(
    name
    for name in ("msvcrt", "winreg", "_winapi", "posix", "fcntl", "termios")
    if importlib.util.find_spec(name) is None
)


def test_a_module_for_another_platform_is_left_out() -> None:
    passes({OTHER: f"import {FOREIGN}\n"}, imported=True)


def test_a_module_that_is_not_there_is_still_found() -> None:
    patch = {OTHER: "import demo_absent\n"}
    violates(7, patch, "raised ModuleNotFoundError", also=(8,), imported=True)


def _imported(patch: dict[str, str | None], compiled: bool = False) -> list[str]:
    """Clause 7's import half alone: in this process, pytest makes every warning an error."""
    with tempfile.TemporaryDirectory() as directory, built(Path(directory), patch) as root:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            if compiled:  # the bytecode cache holds every module, compiled before
                for path in (root / "src").rglob("*.py"):
                    py_compile.compile(str(path), doraise=True)
            project = find_project(root)
            sources = project_sources(project)
        return [str(f) for f in clause_07.check_import(root, project, sources)]


def test_a_dependencys_own_warning_on_import_is_not_the_modules() -> None:
    dependency = f"site/{DEPENDENCY}/__init__.py"
    source = "import warnings\n\nwarnings.warn('old', DeprecationWarning, stacklevel=1)\n"
    assert _imported({dependency: source + FILES[dependency]}) == []


def test_a_warning_given_while_compiling_is_found_whatever_the_cache_holds() -> None:
    found = _imported({OTHER: "import re\n\nDIGITS = re.compile('\\d+')\n"}, compiled=True)
    assert any("importing demo_module.other warned SyntaxWarning" in f for f in found), found


def test_a_warning_given_past_the_modules_own_frame_is_the_modules() -> None:
    source = "import warnings\n\nwarnings.warn('old', DeprecationWarning, stacklevel=2)\n"
    found = _imported({OTHER: source})
    assert any("importing demo_module.other warned DeprecationWarning" in f for f in found), found


def test_only_the_packages_own_files_are_compiled_afresh() -> None:
    # The bytecode cache serves everything else: recompiling the world can pass 60 seconds.
    passes({OTHER: "import sys\n\nassert sys.pycache_prefix is None\n"}, imported=True)


def test_a_module_an_optional_build_leaves_out_is_still_found() -> None:
    source = "raise ModuleNotFoundError('no _sqlite3', name='_sqlite3')\n"
    violates(7, {OTHER: source}, "raised ModuleNotFoundError: no _sqlite3", imported=True)


def test_the_script_and_the_kit_agree_on_the_platform_only_modules() -> None:
    spec = importlib.util.spec_from_file_location("_charter_script", _probe._SCRIPT)
    assert spec is not None and spec.loader is not None
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    assert script.PLATFORM_ONLY == _probe.PLATFORM_ONLY


def test_the_probe_lists_the_modules_the_source_model_lists() -> None:
    patch = {f"src/{PACKAGE}/plain/inner.py": "", MAIN: ""}
    with tempfile.TemporaryDirectory() as directory, built(Path(directory), patch) as root:
        project = find_project(root)
        listed = [s.module for s in project_sources(project) if "__main__" not in s.module]
        assert list(_probe.project_modules(project)) == listed
        assert "demo_module.plain.inner" in listed
