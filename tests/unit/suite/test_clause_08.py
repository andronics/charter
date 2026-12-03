"""Clause 8: imports are the standard library, the module and what it declares; never a kit."""

import ast
from pathlib import Path

import pytest

from charter.suite import test_clause_08_dependencies as clause_08
from charter.suite._source import SourceFile
from tests.unit.suite.builder import CONFIG, DEPENDENCY, FILES, PACKAGE, SUITE
from tests.unit.suite.harness import passes, violates

# A module nothing imports: it is read, never run.
OTHER = f"src/{PACKAGE}/other.py"
BODY = "    source = os.environ if environ is None else environ\n"
METADATA = f"site/{PACKAGE}-1.0.0.dist-info/METADATA"
TYPE_ONLY = "from typing import TYPE_CHECKING\n\nif TYPE_CHECKING:\n"


def declaring(*requirements: str) -> dict[str, str | None]:
    return {METADATA: FILES[METADATA] + "".join(f"Requires-Dist: {r}\n" for r in requirements)}


def installed(name: str, *record: str, entry_points: str | None = None) -> dict[str, str | None]:
    """A distribution's dist-info, with these files in its RECORD and on disk."""
    info = f"site/{name.replace('-', '_')}-1.0.0.dist-info"
    # importlib.metadata drops a recorded file that doesn't exist.
    files: dict[str, str | None] = {
        f"site/{path}": FILES.get(f"site/{path}", "") for path in record
    }
    return {
        **files,
        f"{info}/METADATA": f"Metadata-Version: 2.1\nName: {name}\nVersion: 1.0.0\n",
        f"{info}/RECORD": "".join(f"{path},,\n" for path in record) if record else None,
        f"{info}/entry_points.txt": entry_points,
    }


@pytest.mark.parametrize(
    "source",
    [
        "import requests\n",
        "import requests.adapters\n",
        "import os, requests as http\n",
        "from requests import get\n",
        "from requests import *\n",
        "def fetch() -> None:\n    import requests\n",
        "class C:\n    def f(self) -> None:\n        from requests import get\n",
        "try:\n    import requests\nexcept ImportError:\n    requests = None\n",
        TYPE_ONLY + "    pass\nelse:\n    import requests\n",
        "TYPE_CHECKING = False\nif TYPE_CHECKING:\n    import requests\n",
        "import importlib\n\nimportlib.import_module('requests')\n",
        "import importlib as loader\n\nloader.import_module(name='requests.adapters')\n",
        "from importlib import import_module\n\nimport_module('requests')\n",
        "__import__('requests')\n",
    ],
    ids=[
        "import",
        "submodule",
        "second-name",
        "from",
        "star",
        "deferred",
        "nested",
        "optional",
        "type-checking-else",
        "own-flag",
        "import-module",
        "import-module-keyword",
        "import-module-from",
        "dunder-import",
    ],
)
def test_an_undeclared_import_is_found(source: str) -> None:
    violates(8, {OTHER: source}, "`requests`")


def test_a_setup_function_is_not_exempt() -> None:
    body = FILES[CONFIG].replace(BODY, "    import requests\n\n" + BODY)
    violates(8, {CONFIG: body}, "`requests`")


@pytest.mark.parametrize(
    "source",
    [
        "import os\nimport os.path\nfrom collections.abc import Mapping\nimport __main__\n",
        "from __future__ import annotations\n",
        "from . import config\nfrom .errors import DemoError\n",
        f"import {PACKAGE}.config\nfrom {PACKAGE} import errors\n",
        f"import {DEPENDENCY}\nfrom {DEPENDENCY} import join\n",
        TYPE_ONLY + "    import requests\n    from charter import Manifest\n",
        TYPE_ONLY + "    import importlib\n\n    importlib.import_module('requests')\n",
        "NOTE = 'import requests'\n",
        "import importlib\n\nimportlib.import_module('.config', __package__)\n",
        "def load(name: str) -> None:\n    __import__(name)\n",
        "def load(loader: object) -> None:\n    loader.import_module('requests')  # type: ignore\n",
    ],
    ids=[
        "stdlib",
        "future",
        "relative",
        "own-package",
        "declared",
        "type-checking",
        "type-checking-call",
        "string",
        "relative-call",
        "computed",
        "other-import-module",
    ],
)
def test_an_allowed_import_passes(source: str) -> None:
    passes({OTHER: source})


@pytest.mark.parametrize(
    ("name", "requirement", "record", "source"),
    [
        ("My.Lib", "My.Lib>=2; python_version>='3'", "my_lib/__init__.py", "import my_lib\n"),
        ("single", "single", "single.py", "import single\n"),
        ("native", "native (>=1)", "native.cpython-313-x86_64-linux-gnu.so", "import native\n"),
        ("extra-lib", "extra-lib[fast] ; extra == 'x'", "extra_lib/a.py", "import extra_lib\n"),
    ],
    ids=["normalised-with-marker", "single-file", "extension", "optional-extra"],
)
def test_a_dependency_installed_under_its_own_name_is_allowed_and_no_other(
    name: str, requirement: str, record: str, source: str
) -> None:
    # Beside its own top level: what an installer records outside any import package.
    outside = ("../bin/tool", "__pycache__/x.cpython-313.pyc", "x-1.0.data/data/y")
    patch = {**declaring(requirement), **installed(name, record, *outside)}
    passes({**patch, OTHER: source})
    violates(8, {**patch, OTHER: source + "import requests\n"}, "`requests`")


def test_a_requirement_of_the_modules_own_extra_is_not_a_dependency_to_map() -> None:
    patch = declaring("demo-module[fast]; extra == 'all'")
    violates(8, {**patch, OTHER: "import requests\n"}, "`requests`")


@pytest.mark.parametrize(
    "record",
    [
        ("yaml/__init__.py",),
        ("pyyaml/__init__.py", "_pyyaml/__init__.py"),
        ("pyyaml/__init__.py", "__editable__.pyyaml.pth"),
        (),
        None,
    ],
    ids=["other-name", "two-names", "editable", "no-record", "not-installed"],
)
def test_not_yet_handled_an_unmappable_dependency_hides_undeclared_imports(
    record: tuple[str, ...] | None,
) -> None:
    patch = declaring("pyyaml")
    if record is not None:
        patch.update(installed("pyyaml", *record))
    passes({**patch, OTHER: "import yaml\nimport requests\n"})


@pytest.mark.parametrize(
    "source",
    [
        "import charter\n",
        "from charter import Manifest\n",
        "def f() -> None:\n    import charter.suite\n",
        "__import__('charter')\n",
    ],
    ids=["import", "from", "deferred", "call"],
)
def test_importing_the_kit_is_found_even_when_declared(source: str) -> None:
    violates(8, {**declaring("charter"), OTHER: source}, "a kit")


@pytest.mark.parametrize(
    "source",
    [
        f"import {DEPENDENCY}.suite\n",
        f"from {DEPENDENCY}.suite import test_x\n",
        f"from {DEPENDENCY} import suite\n",
        f"import importlib\n\nimportlib.import_module('{DEPENDENCY}.suite')\n",
    ],
    ids=["import", "from-inside", "from-parent", "call"],
)
def test_importing_an_installed_suite_is_found_but_not_its_distribution(source: str) -> None:
    definer = installed(
        "demo-dep",
        f"{DEPENDENCY}/__init__.py",
        entry_points=f"[charter.suites]\nother-v1 = {DEPENDENCY}.suite\n",
    )
    passes({**definer, OTHER: f"import {DEPENDENCY}\nimport {DEPENDENCY}.suites_like\n"})
    violates(8, {**definer, OTHER: source}, f"`{DEPENDENCY}.suite`")


@pytest.mark.parametrize(
    "source",
    [
        f"import {PACKAGE}.suite\n",
        f"from {PACKAGE}.suite import test_demo\n",
        f"from {PACKAGE} import suite\n",
        "from . import suite\n",
        "from .suite import test_demo\n",
        "def f() -> None:\n    from .suite.test_demo import test_demo\n",
        f"__import__('{PACKAGE}.suite')\n",
    ],
    ids=["import", "from", "from-package", "relative", "relative-inside", "deferred", "call"],
)
def test_importing_the_modules_own_suite_is_found(source: str) -> None:
    violates(8, {OTHER: source}, f"`{PACKAGE}.suite`")


def test_the_claimants_own_suite_is_not_bound() -> None:
    passes({SUITE: FILES[SUITE] + "\nimport charter\nimport requests\n"})


def test_the_kit_may_import_itself_but_not_its_suite() -> None:
    tree = ast.parse("import charter\nfrom charter import _errors\nimport charter.suite\n")
    source = SourceFile(path=Path("charter/_cli.py"), module="charter._cli", tree=tree)
    findings = clause_08.check_imports(
        [source], "charter", ("charter.suite",), ("charter.suite",), clause_08.Declared()
    )
    assert [(f.line, f.clause) for f in findings] == [(3, 8)]


def test_known_gap_a_relative_import_by_call_of_the_own_suite_passes() -> None:
    passes({OTHER: "import importlib\n\nimportlib.import_module('.suite', __package__)\n"})
