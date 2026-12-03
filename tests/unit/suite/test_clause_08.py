"""Clause 8: imports are the standard library, the module and what it declares; never a kit."""

import ast
import sys
from pathlib import Path

import pytest

from charter.suite import test_clause_08_dependencies as clause_08
from charter.suite._source import SourceFile
from tests.unit.suite.builder import (
    CONFIG,
    DEPENDENCY,
    FILES,
    PACKAGE,
    SUITE,
    declaring,
    installed,
)
from tests.unit.suite.harness import passes, violates

# A module nothing imports: it is read, never run.
OTHER = f"src/{PACKAGE}/other.py"
BODY = "    source = os.environ if environ is None else environ\n"
TYPE_ONLY = "from typing import TYPE_CHECKING\n\nif TYPE_CHECKING:\n"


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
        "__import__('requests', level=0)\n",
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
        "dunder-import-level-0",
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
        "__import__('requests', globals(), None, (), 1)\n",
        "__import__('requests', level=2)\n",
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
        "dunder-import-relative",
        "dunder-import-relative-keyword",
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
        # Tags of another interpreter or platform: what a RECORD holds isn't what this one runs.
        ("native", "native", "native.cpython-399-x86_64-linux-gnu.so", "import native\n"),
        ("native", "native", "native.cp312-win_amd64.pyd", "import native\n"),
        ("native", "native", "native.abi3.so", "import native\n"),
        ("native", "native", "native.cpython-399.pyc", "import native\n"),
        ("extra-lib", "extra-lib[fast] ; extra == 'x'", "extra_lib/a.py", "import extra_lib\n"),
    ],
    ids=[
        "normalised-with-marker",
        "single-file",
        "extension",
        "extension-other-python",
        "extension-windows",
        "extension-stable-abi",
        "bytecode",
        "optional-extra",
    ],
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


# An editable install's .pth, as uv and hatchling write it: a directory, relative to site/.
EDITABLE = {
    "site/_sibling.pth": "# the sibling's source\n../sibling/src\n",
    "sibling/src/sibling_pkg/__init__.py": "",
    "sibling/src/sibling_mod.py": "",
}
# As setuptools writes it: an import of a finder that maps each top level to its directory.
FINDER = "__editable___sibling_1_0_0_finder"
SETUPTOOLS = {
    "site/__editable__.sibling-1.0.0.pth": f"import {FINDER}; {FINDER}.install()\n",
    f"site/{FINDER}.py": (
        "MAPPING: dict[str, str] = {'sibling_pkg': '/x/sibling_pkg', 'sibling_mod': '/x/m.py'}\n"
        "NAMESPACES: dict[str, list[str]] = {}\n"
    ),
}


@pytest.mark.parametrize(
    ("patch", "source"),
    [
        (
            {**declaring("PyYAML>=6"), **installed("PyYAML", "yaml/__init__.py", "_yaml/a.py")},
            "import yaml\nimport _yaml\n",
        ),
        (
            {**declaring("sibling"), **installed("sibling", "_sibling.pth"), **EDITABLE},
            "import sibling_pkg\nimport sibling_mod\n",
        ),
        (
            {
                **declaring("sibling"),
                **installed("sibling", "__editable__.sibling-1.0.0.pth", f"{FINDER}.py"),
                **SETUPTOOLS,
            },
            "import sibling_pkg\nimport sibling_mod\n",
        ),
        (
            {
                **declaring("opentelemetry-api"),
                **installed("opentelemetry-api", "opentelemetry/trace/__init__.py"),
                # Installed beside it, undeclared, in the same namespace package.
                **installed("opentelemetry-semantic", "opentelemetry/semconv/__init__.py"),
            },
            "from opentelemetry import trace\nimport opentelemetry.semconv\n",
        ),
        (
            # A .pth inside a package is data, not an editable install: the files still map.
            {
                **declaring("pyyaml"),
                **installed("pyyaml", "yaml/__init__.py", "yaml/data/x.pth"),
                "site/yaml/data/x.pth": "../../../sibling/src\n",
                **EDITABLE,
            },
            "import yaml\n",
        ),
        (
            # Not installed, as its marker or extra leaves it out: its own name is all that's known.
            declaring("my.lib; sys_platform == 'win32'", "other[x]; extra == 'all'"),
            "import my_lib\nimport other\n",
        ),
    ],
    ids=["other-name", "editable", "editable-setuptools", "namespace", "nested-pth", "unmapped"],
)
def test_a_declared_dependency_is_mapped_to_its_import_names(
    patch: dict[str, str | None], source: str
) -> None:
    passes({**patch, OTHER: source})
    violates(8, {**patch, OTHER: source + "import requests\n"}, "`requests`")


@pytest.mark.parametrize(
    ("requirements", "patch", "source", "fragment"),
    [
        (
            # demo-dep needs it, so it's installed; the module imports it without declaring it.
            (),
            {
                **installed("demo-dep", f"{DEPENDENCY}/__init__.py", requires=("helper",)),
                **installed("helper", "helper/__init__.py"),
            },
            "import helper\n",
            "`helper`, from `helper`",
        ),
        ((), {}, "import nowhere_to_be_found\n", "`nowhere_to_be_found`: no installed"),
        ((), {}, "import pytest\n", "`pytest`, from `pytest`"),
        (
            # Only one provider of a namespace package is declared.
            ("opentelemetry-api",),
            {
                **installed("opentelemetry-api", "opentelemetry/trace/__init__.py"),
                **installed("opentelemetry-sdk", "opentelemetry/sdk/__init__.py"),
                **installed("pyyaml", "yaml/__init__.py"),
            },
            "import yaml\n",
            "`yaml`, from `pyyaml`",
        ),
        (
            # A declared dependency that isn't installed answers to its own name only.
            ("pyyaml; extra == 'yaml'",),
            {},
            "import yaml\n",
            "`yaml`: no installed distribution provides it; `pyyaml`, `unmapped` declared but not",
        ),
        (
            # An editable install's directory isn't its own: another top level there is undeclared.
            (),
            {**installed("sibling", "_sibling.pth"), **EDITABLE},
            "import sibling_pkg\n",
            "`sibling_pkg`: no installed",
        ),
        (
            ("pyyaml",),
            {
                **installed("pyyaml", "yaml/__init__.py", "yaml/data/x.pth"),
                "site/yaml/data/x.pth": "../../../sibling/src\n",
                **EDITABLE,
            },
            "import sibling_pkg\n",
            "`sibling_pkg`: no installed",
        ),
    ],
    ids=[
        "transitive",
        "not-installed",
        "pytest",
        "beside-a-namespace",
        "not-installed-dependency",
        "undeclared-editable",
        "nested-pth",
    ],
)
def test_an_undeclared_import_is_found_whatever_else_is_declared(
    requirements: tuple[str, ...], patch: dict[str, str | None], source: str, fragment: str
) -> None:
    # Beside a declared dependency that can't be mapped, which once hid every finding.
    declared = declaring("unmapped; extra == 'never'", *requirements)
    violates(8, {**declared, **patch, OTHER: source}, fragment)


@pytest.mark.parametrize(
    "files",
    [
        {"site/_sibling.pth": "../nowhere\n"},
        {"site/_sibling.pth": "import missing_finder; missing_finder.install()\n"},
        {"site/_sibling.pth": "import broken; broken.install()\n", "site/broken.py": "MAPPING = {"},
        {"site/_sibling.pth": "import\n"},
    ],
    ids=["no-directory", "no-finder", "finder-not-python", "bare-import"],
)
def test_an_editable_install_that_cant_be_read_maps_its_own_name_only(
    files: dict[str, str | None],
) -> None:
    """Read as far as it goes: nothing it should have named passes, and nothing breaks."""
    patch = {**declaring("sibling"), **installed("sibling", "_sibling.pth"), **files}
    passes({**patch, OTHER: "import sibling\n"})
    violates(8, {**patch, OTHER: "import sibling_pkg\n"}, "`sibling` installed, but")


def test_an_unread_dependency_answers_to_its_name_in_any_case() -> None:
    passes({**declaring("PyQt6; extra == 'qt'"), OTHER: "import PyQt6\n"})


# A repository root: a flat layout, with the helpers beside the package that no one imports.
FLAT = {
    "sibling/pyproject.toml": "",
    "sibling/sibling_ext.cpython-399-x86_64-linux-gnu.so": "",
    "sibling/sibling_pkg/__init__.py": "",
    "sibling/sibling_mod.py": "",
    "sibling/tests/__init__.py": "",
    "sibling/scripts/tool.py": "",
    "sibling/setup.py": "",
}


@pytest.mark.parametrize("helper", ["tests", "scripts", "setup"])
def test_a_flat_editable_install_provides_its_packages_not_its_helpers(helper: str) -> None:
    patch = {
        **declaring("sibling"),
        **installed("sibling", "_sibling.pth"),
        "site/_sibling.pth": "../sibling\n",
        **FLAT,
    }
    passes({**patch, OTHER: "import sibling_pkg\nimport sibling_mod\nimport sibling_ext\n"})
    violates(8, {**patch, OTHER: f"import {helper}\n"}, f"`{helper}`")


@pytest.mark.parametrize("name", ["tests", "scripts", "src", "docs"])
def test_the_modules_own_editable_install_provides_nothing_but_itself(name: str) -> None:
    own = {
        f"site/{PACKAGE}-1.0.0.dist-info/RECORD": f"_{PACKAGE}.pth,,\n",
        f"site/_{PACKAGE}.pth": "..\n",
        "tests/__init__.py": "",
        "scripts/tool.py": "",
    }
    violates(8, {**own, OTHER: f"import {name}\n"}, f"`{name}`")


@pytest.mark.parametrize(
    ("pth", "module", "text"),
    [
        (
            "_sibling.pth",
            "_sibling",
            "from editables.redirector import RedirectingFinder as F\n\nF.install()\n"
            "F.map_module('sibling_pkg', '/x/sibling_pkg/__init__.py')\n"
            "F.map_module('sibling_mod', '/x/sibling_mod.py')\n",
        ),
        (
            "sibling-editable.pth",
            "_sibling_editable_loader",
            "def install(*args: object) -> None:\n    pass\n\n\n"
            "install(\n    {'sibling_pkg', 'sibling_mod'},\n    '/build',\n    ['ninja'],\n"
            "    False,\n)\n",
        ),
        (
            "_sibling_editable.pth",
            "_sibling_editable",
            "install({'sibling_pkg': '/x/__init__.py', 'sibling_pkg.sub': '/x/sub.py'},"
            " {'sibling_mod.so': '/w/m.so', 'sibling_mod': '/w/m'}, None, False, True)\n",
        ),
    ],
    ids=["editables", "meson-python", "scikit-build-core"],
)
def test_an_editable_redirector_is_read(pth: str, module: str, text: str) -> None:
    patch = {
        **declaring("sibling"),
        **installed("sibling", pth, f"{module}.py"),
        f"site/{pth}": f"import {module}; {module}.install()\n",
        f"site/{module}.py": text,
    }
    passes({**patch, OTHER: "import sibling_pkg\nimport sibling_mod\n"})
    violates(8, {**patch, OTHER: "import requests\n"}, "`requests`")


def test_a_requirement_whose_name_cant_be_read_is_ignored() -> None:
    passes(declaring("@not-a-name"))


def test_a_declared_dependency_that_isnt_installed_is_found() -> None:
    violates(8, declaring("pyyaml>=6"), "`pyyaml`, which isn't installed")


@pytest.mark.parametrize(
    ("patch", "fragment"),
    [
        (
            installed("demo-dep", f"{DEPENDENCY}/__init__.py", requires=("Demo_Module>=1",)),
            "`demo-dep` depends back on `demo-module`: demo-dep -> Demo_Module",
        ),
        (
            {
                **installed("demo-dep", f"{DEPENDENCY}/__init__.py", requires=("middle",)),
                **installed("middle", "middle/__init__.py", requires=("demo-module",)),
            },
            "demo-dep -> middle -> demo-module",
        ),
        (
            {
                **declaring("other; extra == 'all'"),
                **installed("other", "other/__init__.py", requires=("demo-module",)),
            },
            "`other` depends back",
        ),
        (
            {
                **installed(
                    "demo-dep", f"{DEPENDENCY}/__init__.py", requires=("middle[Plug.Ins]",)
                ),
                **installed(
                    "middle", "middle/__init__.py", requires=("demo-module; extra == 'plug-ins'",)
                ),
            },
            "demo-dep -> middle -> demo-module",
        ),
        (
            {
                **declaring("other[plugins]; extra == 'all'"),
                **installed(
                    "other", "other/__init__.py", requires=("demo-module; extra == 'plugins'",)
                ),
            },
            "`other` depends back",
        ),
        (
            installed(
                "demo-dep",
                f"{DEPENDENCY}/__init__.py",
                requires=("demo-module; python_version >= '3' or extra == 'x'",),
            ),
            "demo-dep -> demo-module",
        ),
    ],
    ids=[
        "direct",
        "through-another",
        "from-an-extra",
        "through-a-requested-extra",
        "requested-from-the-start",
        "not-only-an-extra",
    ],
)
def test_a_dependency_that_depends_back_on_the_module_is_found(
    patch: dict[str, str | None], fragment: str
) -> None:
    violates(8, patch, fragment)


@pytest.mark.parametrize(
    "patch",
    [
        installed("demo-dep", f"{DEPENDENCY}/__init__.py", requires=("demo-module; extra == 'x'",)),
        {
            **installed("demo-dep", f"{DEPENDENCY}/__init__.py", requires=("loop",)),
            **installed("loop", "loop/__init__.py", requires=("demo-dep",)),
        },
        {
            **installed("demo-dep", f"{DEPENDENCY}/__init__.py", requires=("middle[other]",)),
            **installed(
                "middle", "middle/__init__.py", requires=("demo-module; extra == 'plugins'",)
            ),
        },
        # Not installed, so not followed: a cycle through it isn't seen.
        installed("demo-dep", f"{DEPENDENCY}/__init__.py", requires=("absent",)),
    ],
    ids=["extra-gated", "loop-among-dependencies", "other-extra", "known-gap-not-installed"],
)
def test_what_isnt_a_cycle_back_to_the_module_passes(patch: dict[str, str | None]) -> None:
    passes(patch)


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
    # Declared in an extra, so that only the import is wrong.
    violates(8, {**declaring("charter; extra == 'x'"), OTHER: source}, "a kit")


@pytest.mark.parametrize(
    "requirement",
    [
        "charter",
        "Charter>=0",
        "charter; python_version >= '3'",
        "charter; extra == 'x' or os_name != ''",
    ],
    ids=["bare", "versioned", "platform-marker", "not-only-an-extra"],
)
def test_the_kit_as_a_run_time_requirement_is_found(requirement: str) -> None:
    violates(8, declaring(requirement), "nothing depends at run time on a kit")


def test_the_kit_in_an_extra_passes() -> None:
    passes(declaring("charter; extra == 'suite'", "charter; extra == 'dev' and os_name != ''"))


# A distribution that publishes a suite, as a role definer or a clause 10 API package does.
DEFINER = installed(
    "definer", "definer/__init__.py", entry_points="[charter.suites]\nrole-v1 = definer.suite\n"
)


@pytest.mark.parametrize(
    "source",
    ["", "from typing import TYPE_CHECKING\n\nif TYPE_CHECKING:\n    import definer\n"],
    ids=["never-imported", "type-checking-only"],
)
def test_a_run_time_requirement_on_a_suite_nothing_imports_is_found(source: str) -> None:
    violates(8, {**declaring("definer"), **DEFINER, OTHER: source}, "`definer`, which publishes")


@pytest.mark.parametrize(
    ("requirement", "source"),
    [
        # A module below this one that also defines a role: its code is what's depended on.
        ("definer", "import definer\n"),
        ("definer", "def f() -> None:\n    from definer import thing\n"),
        ("definer; extra == 'suite'", ""),
    ],
    ids=["imported", "imported-late", "extra"],
)
def test_a_definer_whose_code_is_used_or_that_an_extra_brings_passes(
    requirement: str, source: str
) -> None:
    passes({**declaring(requirement), **DEFINER, OTHER: source})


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
        [source], "charter", ("charter.suite",), ("charter.suite",), clause_08.Dependencies()
    )
    assert [(f.line, f.clause) for f in findings] == [(3, 8)]


def test_known_gap_a_relative_import_by_call_of_the_own_suite_passes() -> None:
    passes({OTHER: "import importlib\n\nimportlib.import_module('.suite', __package__)\n"})


# One namespace, two distributions: only one of them publishes a suite.
SHARED = {
    **declaring("definer-ns", "other-ns"),
    **installed(
        "definer-ns",
        "ns/definer/__init__.py",
        entry_points="[charter.suites]\nrole-v1 = ns.definer.suite\n",
    ),
    **installed("other-ns", "ns/other/__init__.py", "ns/single.py"),
}


@pytest.mark.parametrize(
    "source",
    ["import ns.other\n", "from ns import other\n", "from ns.single import x\n", "import ns\n"],
    ids=["import", "from", "module", "bare"],
)
def test_importing_a_neighbour_in_a_namespace_does_not_use_a_definer(source: str) -> None:
    violates(8, {**SHARED, OTHER: source}, "`definer-ns`, which publishes")


@pytest.mark.parametrize(
    "source",
    ["import ns.definer\n", "from ns import definer\n", "from ns.definer.deep import x\n"],
    ids=["import", "from", "inside"],
)
def test_importing_a_definers_part_of_a_namespace_passes(source: str) -> None:
    passes({**SHARED, OTHER: source})


def test_known_gap_a_namespace_provider_whose_files_say_nothing_counts_as_used() -> None:
    editable = installed(
        "definer-ns", "_definer.pth", entry_points="[charter.suites]\nrole-v1 = ns.definer.suite\n"
    )
    patch = {
        **SHARED,
        **editable,
        "site/_definer.pth": "../sibling\n",
        "sibling/ns/definer/__init__.py": "",
    }
    passes({**patch, OTHER: "import ns.other\n"})


def test_an_import_of_a_name_only_a_newer_python_has_passes() -> None:
    passes({OTHER: "import sys\n\nif sys.version_info >= (3, 14):\n    import annotationlib\n"})


# What the oldest Python the kit supports, 3.13, has; OTHER_PYTHONS holds every other one's
# differences. This fails on a new Python whose standard library adds or drops a name.
_FLOOR = Path(__file__).with_name("stdlib-3.13.txt")


def test_every_standard_library_name_of_a_supported_python_is_known() -> None:
    floor = frozenset(_FLOOR.read_text().split())
    if sys.version_info[:2] == (3, 13):
        assert sys.stdlib_module_names == floor
    unknown = (sys.stdlib_module_names ^ floor) - clause_08.OTHER_PYTHONS
    assert not unknown, f"add to OTHER_PYTHONS what this Python adds or drops: {sorted(unknown)}"
