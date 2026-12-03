"""charter-v1's tests, pinned: one that is dropped, renamed, skipped or multiplied fails here.

The runner counts what a run collects, but not what the suite should have held, so a deleted test
would pass every claimant. Changing the list changes what membership is checked by.
"""

import ast
import os
from pathlib import Path

import pytest

import charter.suite
from charter._cli import PYTEST_ENVIRONMENT, pytest_args, without_environment

SUITE = Path(charter.suite.__path__[0])

NODE_IDS = [
    f"test_clause_{module}.py::test_{name}"
    for module, names in {
        "01_record": ("the_scope_record_exists", "every_setup_entry_names_a_function"),
        "02_surface": (
            "all_lists_unique_names_that_resolve",
            "the_surface_is_fully_typed",
            "the_surface_matches_the_snapshot",
        ),
        "03_versioning": ("the_version_is_semver_and_at_least_1_0_0_once_released",),
        "04_configuration": ("the_environment_is_read_only_in_setup_functions",),
        "05_observability": (
            "no_opentelemetry_sdk_or_exporter_is_declared",
            "nothing_prints_or_configures_logging_outside_setup_functions",
        ),
        "06_errors": ("errors_derive_from_one_exported_base_and_each_has_a_category",),
        "07_lifecycle": (
            "importing_every_module_does_nothing",
            "nothing_is_released_in_del_or_an_exit_hook",
        ),
        "08_dependencies": (
            "every_import_is_allowed",
            "no_declared_dependency_depends_back_on_the_module",
        ),
    }.items()
    for name in names
]

# What would leave a test unrun, forgive its failure, or run it a number of times the claimant
# decides.
FORBIDDEN = frozenset(
    {
        *("skip", "skipif", "xfail", "importorskip"),
        *("SkipTest", "skipIf", "skipUnless"),  # unittest's
        *("parametrize", "pytest_generate_tests"),
    }
)


def forbidden(source: str) -> list[str]:
    """Each use of a FORBIDDEN name: an attribute, an import, a def, a whole string (as `getattr`
    takes it), or a name loaded that nothing in the file binds. `params=` parametrizes a fixture.
    A parameter or local that only shares a name (clause 6 has a `skip`) is not one."""
    tree = ast.parse(source)
    bound = {node.arg for node in ast.walk(tree) if isinstance(node, ast.arg)}
    bound |= {
        node.id
        for node in ast.walk(tree)
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store)
    }
    found = []
    for node in ast.walk(tree):
        match node:
            case ast.Attribute(attr=name) if name in FORBIDDEN:
                found.append(name)
            case ast.Name(id=name, ctx=ast.Load()) if name in FORBIDDEN - bound:
                found.append(name)
            case ast.alias(name=name) if name.split(".")[-1] in FORBIDDEN:
                found.append(name)
            case ast.FunctionDef(name=name) if name in FORBIDDEN:
                found.append(name)
            case ast.Constant(value=str(name)) if name in FORBIDDEN:
                found.append(name)
            case ast.keyword(arg="params"):
                found.append("params=")
    return found


class _Collected:
    def __init__(self) -> None:
        self.node_ids: list[str] = []

    def pytest_collection_finish(self, session: pytest.Session) -> None:
        self.node_ids = [item.nodeid for item in session.items]


def collect() -> list[str]:
    """The suite's node ids, collected as the runner calls pytest, with the suite as the root so
    they don't depend on where it is installed."""
    collected = _Collected()
    arguments = [*pytest_args({"charter-v1": SUITE}, SUITE, Path.cwd()), "--collect-only", "-q"]
    # As the runner does: either variable would filter or extend what is pinned here.
    with without_environment(os.environ, PYTEST_ENVIRONMENT):
        assert pytest.main(arguments, plugins=[collected]) == 0
    return collected.node_ids


def test_the_suite_collects_exactly_these_tests() -> None:
    assert collect() == NODE_IDS


def test_the_inventory_ignores_pytests_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PYTEST_ADDOPTS", "-k nothing_matches")
    monkeypatch.setenv("PYTEST_PLUGINS", "no_such_plugin")
    assert collect() == NODE_IDS


def test_no_suite_source_skips_xfails_or_parametrizes() -> None:
    sources = sorted(SUITE.rglob("*.py"))
    assert len({path.name for path in sources} & {i.split("::")[0] for i in NODE_IDS}) == 8
    found = {
        path.name: names
        for path in sources
        if (names := forbidden(path.read_text(encoding="utf-8")))
    }
    assert not found


@pytest.mark.parametrize(
    "source",
    [
        "import pytest\npytest.skip('x')\n",
        "import pytest\n\n@pytest.mark.skipif(True, reason='x')\ndef test_t(): ...\n",
        "import pytest\n\n@pytest.mark.xfail\ndef test_t(): ...\n",
        "import pytest\nyaml = pytest.importorskip('yaml')\n",
        "from pytest import importorskip as need\n",
        "import pytest\n\n@pytest.mark.parametrize('a', [1])\ndef test_t(a): ...\n",
        "def pytest_generate_tests(metafunc): ...\n",
        "import pytest\n\n@pytest.fixture(params=[1, 2])\ndef f(request): ...\n",
        "import pytest\ngetattr(pytest, 'skip')('x')\n",
        "import unittest\nraise unittest.SkipTest\n",
        "import unittest\n\n@unittest.skipIf(True, 'x')\ndef test_t(): ...\n",
        "from unittest import skipUnless\n",
        "from x import *\nskip('x')\n",
    ],
)
def test_the_scan_finds_what_it_forbids(source: str) -> None:
    assert forbidden(source)


def test_the_scan_leaves_words_and_locals_alone() -> None:
    source = '"""A skip or xfail."""\n\ndef f(skip):\n    return g(skip)  # parametrize\n'
    assert not forbidden(source)
