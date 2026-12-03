"""The run end to end: a claimant in tmp_path, a definer's suite in a hand-written distribution."""

import os
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path

import pytest

import charter
from charter import _cli, _probe
from tests.unit.conftest import Install, Run, claimant

PASSES = "def test_passes():\n    pass\n"


def suite(
    install: Install,
    tests: Mapping[str, str],
    *,
    contract: str = "demo-v1",
    package: str = "demo_suite",
) -> Path:
    """A definer offering `contract`, whose suite package holds `tests` (file name to source)."""
    modules = {f"{package}/__init__.py": "", **{f"{package}/{n}": s for n, s in tests.items()}}
    return install(f"{package}-definer", suites={contract: package}, modules=modules) / package


def role(tmp_path: Path, files: Mapping[str, str] | None = None) -> Path:
    """A role-only claimant: not a module, not installed, claiming demo-v1."""
    return claimant(tmp_path / "claimant", ["demo-v1"], files=files)


def test_a_claim_whose_every_test_passes_exits_0(
    install: Install, tmp_path: Path, run: Run
) -> None:
    suite(install, {"test_a.py": PASSES, "test_b.py": PASSES})
    outcome = run(role(tmp_path))
    assert outcome.code == 0, outcome.err
    assert "2 passed" in outcome.out
    assert outcome.err.startswith("charter: demo-v1: every test passed")


@pytest.mark.parametrize(
    ("source", "reason"),
    [
        ("def test_fails():\n    assert False\n", "test_fails: failed in call"),
        (
            "import pytest\n\n@pytest.mark.skip(reason='later')\ndef test_skipped():\n    pass\n",
            "test_skipped: skipped in setup",
        ),
        (
            "import pytest\n\ndef test_skips():\n    pytest.skip('not here')\n",
            "test_skips: skipped in call",
        ),
        (
            "import pytest\n\n@pytest.mark.xfail\ndef test_x():\n    assert False\n",
            "test_x: xfail or xpass",
        ),
        (
            "import pytest\n\n@pytest.mark.xfail(strict=False)\ndef test_x():\n    pass\n",
            "test_x: xfail or xpass",
        ),
        (
            "import pytest\n\n@pytest.mark.xfail\ndef test_x():\n    pass\n",
            "test_x: failed in call",
        ),
        (
            "import pytest\n\n@pytest.fixture\ndef broken():\n    yield\n    raise RuntimeError\n\n"
            "def test_t(broken):\n    pass\n",
            "test_t: failed in teardown",
        ),
        (
            "import pytest\npytest.skip('whole module', allow_module_level=True)\n",
            "test_x.py: skipped while collecting",
        ),
        (
            "import pytest\npytest.importorskip('a_module_nobody_has')\n",
            "test_x.py: skipped while collecting",
        ),
        ("def test_x(:\n", "test_x.py: failed while collecting"),
        ("import sys\nsys.exit(0)\n", "pytest: exited 3"),
        (
            "import pytest\n\ndef test_ends():\n    pytest.exit('done', returncode=0)\n\n"
            "def test_never_runs():\n    pass\n",
            "test_never_runs: no passing call",
        ),
        ("import sys\n\ndef test_t():\n    sys.exit(0)\n", "test_t: failed in call"),
        (
            "import pytest\npytest.exit('done', returncode=0)\n",
            "test_x.py: failed while collecting",
        ),
    ],
    ids=[
        "fail",
        "skip-mark",
        "skip-call",
        "xfail",
        "xpass",
        "xpass-strict",
        "teardown",
        "module-skip",
        "importorskip",
        "syntax-error",
        "module-sys-exit",
        "pytest-exit-in-test",
        "sys-exit-in-test",
        "pytest-exit-in-module",
    ],
)
def test_anything_but_a_pass_fails_the_run(
    install: Install, tmp_path: Path, run: Run, source: str, reason: str
) -> None:
    suite(install, {"test_x.py": source, "test_ok.py": PASSES})
    outcome = run(role(tmp_path))
    assert outcome.code == 1, outcome.err
    assert reason in outcome.err
    assert "error: " in outcome.err


def errors(err: str) -> list[str]:
    return [line for line in err.splitlines() if line.startswith("error: ")]


@pytest.mark.parametrize(
    ("source", "reason"),
    [
        ("def test_t():\n    assert False\n", "failed in call"),
        ("def test_t(a_fixture_nobody_has):\n    pass\n", "failed in setup"),
        ("import pytest\n\ndef test_t():\n    pytest.skip('no')\n", "skipped in call"),
        (
            "import pytest\n\n@pytest.mark.xfail\ndef test_t():\n    assert False\n",
            "xfail or xpass",
        ),
        (
            "import pytest\n\n@pytest.mark.xfail(strict=False)\ndef test_t():\n    pass\n",
            "xfail or xpass",
        ),
        (
            "import pytest\n\n@pytest.fixture\ndef broken():\n    yield\n    raise RuntimeError\n\n"
            "def test_t(broken):\n    pass\n",
            "failed in teardown",
        ),
    ],
    ids=["call", "setup", "skip", "xfail", "xpass", "teardown"],
)
def test_one_test_that_does_not_pass_gets_one_line(
    install: Install, tmp_path: Path, run: Run, source: str, reason: str
) -> None:
    suite(install, {"test_x.py": source, "test_ok.py": PASSES})
    outcome = run(role(tmp_path))
    assert outcome.code == 1, outcome.err
    assert errors(outcome.err) == [f"error: demo-v1: test_x.py::test_t: {reason}"]


def test_a_failure_does_not_hide_a_test_that_never_ran(
    install: Install, tmp_path: Path, run: Run
) -> None:
    source = (
        "import pytest\n\ndef test_fails():\n    assert False\n\n"
        "def test_ends():\n    pytest.exit('done', returncode=1)\n\n"
        "def test_never_runs():\n    pass\n"
    )
    suite(install, {"test_x.py": source})
    outcome = run(role(tmp_path))
    assert outcome.code == 1
    assert errors(outcome.err) == [
        "error: demo-v1: test_x.py::test_fails: failed in call",
        "error: pytest: ended early: Exit: done",
        "error: demo-v1: test_x.py::test_ends: no passing call",
        "error: demo-v1: test_x.py::test_never_runs: no passing call",
    ]


@pytest.mark.parametrize(
    ("source", "last"),
    [
        ("def test_t():\n    assert False\n", "demo-v1: test_x.py::test_t: failed in call"),
        ("def test_t():\n    pass\n", "charter: demo-v1: every test passed"),
    ],
    ids=["fail", "pass"],
)
def test_piped_output_keeps_the_kits_lines_after_pytests(
    install: Install, tmp_path: Path, source: str, last: str
) -> None:
    # A real process and one pipe, as a CI log is: only there is stdout block-buffered.
    site = suite(install, {"test_x.py": source}).parent
    # Colour codes would split the lines read below; unbuffered output would hide the fault.
    unwanted = ("PYTHONUNBUFFERED", "FORCE_COLOR", "PY_COLORS")
    environment = {k: v for k, v in os.environ.items() if k not in unwanted}
    environment |= {"PYTHONPATH": str(site), "PYTHONDONTWRITEBYTECODE": "1", "NO_COLOR": "1"}
    done = subprocess.run(
        [sys.executable, "-m", "charter"],
        cwd=role(tmp_path),
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        timeout=60,
        check=False,
    )
    lines = done.stdout.splitlines()
    assert lines[-1].endswith(last), done.stdout
    summary = max(i for i, line in enumerate(lines) if line.startswith("=") and " in " in line)
    assert summary == len(lines) - 2, done.stdout


@pytest.mark.parametrize("code", [0, 1])
def test_a_stdout_that_cannot_be_flushed_keeps_the_exit_code(code: int) -> None:
    # A pipe nobody reads. Only a real process shows it: Python flushes again as it exits.
    script = (
        "import sys\nfrom charter._cli import _say\n"
        f"sys.stdout.write('buffered')\n_say('the line')\nraise SystemExit({code})\n"
    )
    environment = {k: v for k, v in os.environ.items() if k != "PYTHONUNBUFFERED"}
    read, write = os.pipe()
    os.close(read)
    try:
        done = subprocess.run(  # noqa: S603 - this interpreter running the script above
            [sys.executable, "-c", script],
            env=environment,
            stdout=write,
            stderr=subprocess.PIPE,
            text=True,
            timeout=60,
            check=False,
        )
    finally:
        os.close(write)
    assert (done.returncode, done.stderr) == (code, "the line\n")


def test_a_suite_that_collects_nothing_fails_beside_one_that_passes(
    install: Install, tmp_path: Path, run: Run
) -> None:
    suite(install, {"test_a.py": PASSES})
    suite(install, {"helpers.py": PASSES}, contract="empty-v1", package="empty_suite")
    outcome = run(claimant(tmp_path / "claimant", ["demo-v1", "empty-v1"]))
    assert outcome.code == 1
    assert "error: empty-v1: collected nothing" in outcome.err


def test_a_real_interrupt_exits_130(install: Install, tmp_path: Path, run: Run) -> None:
    suite(install, {"test_x.py": "def test_t():\n    raise KeyboardInterrupt\n"})
    outcome = run(role(tmp_path))
    assert outcome.code == 130
    assert "interrupted" in outcome.err


def test_a_subclass_of_keyboard_interrupt_is_not_ctrl_c(
    install: Install, tmp_path: Path, run: Run
) -> None:
    source = "class Stop(KeyboardInterrupt):\n    pass\n\ndef test_t():\n    raise Stop\n"
    suite(install, {"test_x.py": source})
    assert run(role(tmp_path)).code == 1


# Isolation (decision 10): nothing of the claimant's pytest setup reaches the run.

DROP_ALL = (
    "def pytest_collection_modifyitems(items):\n    items[:] = []\n"
    "def pytest_runtest_setup(item):\n    raise RuntimeError('claimant hook ran')\n"
)


def test_the_claimants_pytest_configuration_is_ignored(
    install: Install, tmp_path: Path, run: Run
) -> None:
    root = role(tmp_path, files={"conftest.py": DROP_ALL, "tests/conftest.py": DROP_ALL})
    with (root / "pyproject.toml").open("a") as file:
        file.write('[tool.pytest.ini_options]\naddopts = "-k nothing_matches -x"\n')
    suite(install, {"test_a.py": PASSES})
    outcome = run(root)
    assert outcome.code == 0, outcome.err
    assert not (root / ".pytest_cache").exists()


def test_a_conftest_in_the_suite_is_not_loaded(install: Install, tmp_path: Path, run: Run) -> None:
    suite(install, {"test_a.py": PASSES, "conftest.py": DROP_ALL})
    assert run(role(tmp_path)).code == 0


def test_a_pytest_plugin_installed_beside_the_claimant_is_not_loaded(
    install: Install, tmp_path: Path, run: Run
) -> None:
    install("dropper", plugins={"dropper": "dropper"}, modules={"dropper.py": DROP_ALL})
    suite(install, {"test_a.py": PASSES})
    assert run(role(tmp_path)).code == 0


def test_pytest_environment_variables_are_ignored_and_restored(
    install: Install, tmp_path: Path, run: Run, monkeypatch: pytest.MonkeyPatch
) -> None:
    install("dropper", modules={"dropper.py": DROP_ALL})
    monkeypatch.setenv("PYTEST_ADDOPTS", "-k nothing_matches")
    monkeypatch.setenv("PYTEST_PLUGINS", "dropper")
    suite(install, {"test_a.py": PASSES})
    assert run(role(tmp_path)).code == 0
    assert os.environ["PYTEST_ADDOPTS"] == "-k nothing_matches"
    assert os.environ["PYTEST_PLUGINS"] == "dropper"


# The fixtures every suite may ask for.


def test_the_root_and_manifest_fixtures_hold_what_the_runner_read(
    install: Install, tmp_path: Path, run: Run
) -> None:
    root = role(tmp_path)
    source = (
        "from pathlib import Path\nimport charter\n\n"
        "def test_root(project_root):\n"
        f"    assert project_root == Path({str(root.resolve())!r})\n\n"
        "def test_manifest(manifest):\n"
        "    assert manifest == charter.Manifest(contracts=('demo-v1',), record=None)\n"
    )
    suite(install, {"test_x.py": source})
    (root / "sub").mkdir()
    outcome = run(root / "sub")
    assert outcome.code == 0, outcome.out


SUBJECT = (
    "import charter\n\n"
    "def test_project(project):\n"
    "    assert isinstance(project, charter.Project)\n"
    "    assert project.package == 'subj'\n\n"
    "def test_subject(subject):\n"
    "    assert subject.ANSWER == 42\n"
)


def test_a_role_suite_may_ask_for_the_project_and_subject(
    install: Install, tmp_path: Path, run: Run
) -> None:
    install("subj", modules={"subj/__init__.py": "ANSWER = 42\n"})
    suite(install, {"test_x.py": SUBJECT})
    outcome = run(claimant(tmp_path / "claimant", ["demo-v1"], name="subj"))
    assert outcome.code == 0, outcome.out


def test_a_missing_subject_a_suite_asks_for_is_not_found(
    install: Install, tmp_path: Path, run: Run
) -> None:
    suite(install, {"test_x.py": SUBJECT})
    outcome = run(claimant(tmp_path / "claimant", ["demo-v1"], name="subj"))
    assert outcome.code == 4, outcome.err
    assert "error: subject: no installed package 'subj'" in outcome.err


def test_a_charter_claim_finds_the_subject_before_pytest_runs(
    install: Install, tmp_path: Path, run: Run
) -> None:
    suite(install, {"test_x.py": PASSES})
    root = claimant(tmp_path / "claimant", ["charter-v1", "demo-v1"], name="subj", record="r.md")
    outcome = run(root)
    assert outcome.code == 4
    assert outcome.out == ""


@pytest.mark.parametrize(
    "source",
    [
        "raise RuntimeError('broken')\n",
        "import sys\nsys.exit(0)\n",
        "import pytest\npytest.exit('bye', returncode=0)\n",
        "import pytest\npytest.skip('no', allow_module_level=True)\n",
    ],
    ids=["error", "sys-exit", "pytest-exit", "skip"],
)
def test_a_subject_that_fails_to_import_fails_its_tests(
    install: Install, tmp_path: Path, run: Run, source: str
) -> None:
    install("subj", modules={"subj/__init__.py": source})
    suite(install, {"test_x.py": "def test_subject(subject):\n    pass\n"})
    outcome = run(claimant(tmp_path / "claimant", ["demo-v1"], name="subj"))
    assert outcome.code == 1, outcome.err
    assert "subject: importing subj: " in outcome.out
    assert "test_subject: failed in setup" in outcome.err


def test_an_interrupt_while_importing_the_subject_exits_130(
    install: Install, tmp_path: Path, run: Run
) -> None:
    install("subj", modules={"subj/__init__.py": "raise KeyboardInterrupt\n"})
    suite(install, {"test_x.py": "def test_subject(subject):\n    pass\n"})
    assert run(claimant(tmp_path / "claimant", ["demo-v1"], name="subj")).code == 130


# Role fixtures: tests/charter_fixtures.py (decision 11).

USES_CONFIG = "def test_config(config_source):\n    assert config_source == {'a': 1}\n"
FIXTURES = "import pytest\n\n@pytest.fixture\ndef config_source():\n    return {'a': 1}\n"


def test_role_fixtures_come_from_the_claimants_fixtures_module(
    install: Install, tmp_path: Path, run: Run
) -> None:
    suite(install, {"test_x.py": USES_CONFIG})
    files = {
        "tests/charter_fixtures.py": FIXTURES,
        "tests/conftest.py": "raise RuntimeError('a conftest was loaded')\n",
        "tests/other.py": "raise RuntimeError('another module was loaded')\n",
    }
    outcome = run(role(tmp_path, files=files))
    assert outcome.code == 0, outcome.out + outcome.err


def test_without_a_fixtures_module_a_role_fixture_is_missing(
    install: Install, tmp_path: Path, run: Run
) -> None:
    suite(install, {"test_x.py": USES_CONFIG})
    outcome = run(role(tmp_path))
    assert outcome.code == 1
    assert "test_config: failed in setup" in outcome.err


@pytest.mark.parametrize(
    "source",
    [
        FIXTURES + "\n@pytest.fixture\ndef subject():\n    return None\n",
        FIXTURES + "\n@pytest.fixture(name='manifest')\ndef mine():\n    return None\n",
        FIXTURES + "\nproject_root = None\n",
        FIXTURES + "\nproject = None\n",
    ],
    ids=["subject", "renamed", "project_root", "project"],
)
def test_a_reserved_fixture_name_is_invalid(
    install: Install, tmp_path: Path, run: Run, source: str
) -> None:
    suite(install, {"test_x.py": USES_CONFIG})
    outcome = run(role(tmp_path, files={"tests/charter_fixtures.py": source}))
    assert outcome.code == 3, outcome.err
    assert "charter_fixtures.py: defines" in outcome.err
    assert "reserved" in outcome.err
    assert outcome.out == ""


@pytest.mark.parametrize(
    "source",
    [
        FIXTURES + "\ndef pytest_collection_modifyitems(items):\n    items[:] = []\n",
        FIXTURES + "\npytest_plugins = ['dropper']\n",
        FIXTURES
        + "\n@pytest.hookimpl(specname='pytest_collection_modifyitems')\n"
        + "def drop(items):\n    items[:] = []\n",
    ],
    ids=["hook", "pytest-plugins", "renamed-hook"],
)
def test_a_hook_in_the_fixtures_module_is_invalid(
    install: Install, tmp_path: Path, run: Run, source: str
) -> None:
    suite(install, {"test_x.py": USES_CONFIG})
    outcome = run(role(tmp_path, files={"tests/charter_fixtures.py": source}))
    assert outcome.code == 3, outcome.err
    assert "only fixtures" in outcome.err


@pytest.mark.parametrize(
    "source",
    [
        "raise RuntimeError('broken')\n",
        "import sys\nsys.exit(0)\n",
        "import pytest\npytest.exit('bye', returncode=0)\n",
        "import pytest\npytest.skip('no', allow_module_level=True)\n",
        "raise BaseException('stop')\n",
    ],
    ids=["error", "sys-exit", "pytest-exit", "skip", "base-exception"],
)
def test_a_fixtures_module_that_fails_to_import_fails_the_run(
    install: Install, tmp_path: Path, run: Run, source: str
) -> None:
    suite(install, {"test_x.py": PASSES})
    outcome = run(role(tmp_path, files={"tests/charter_fixtures.py": source}))
    assert outcome.code == 1, outcome.err
    assert "error: tests/charter_fixtures.py: importing it: " in outcome.err
    assert outcome.out == ""


def test_an_interrupt_while_importing_the_fixtures_module_exits_130(
    install: Install, tmp_path: Path, run: Run
) -> None:
    suite(install, {"test_x.py": PASSES})
    files = {"tests/charter_fixtures.py": "raise KeyboardInterrupt\n"}
    assert run(role(tmp_path, files=files)).code == 130


# Review findings: each was a way to pass, or fail, wrongly.


@pytest.mark.parametrize(
    "files",
    [
        {
            "test_x.py": (
                "import pytest\n\n@pytest.fixture\ndef ends():\n    yield\n"
                "    pytest.exit('bye', returncode=0)\n\n"
                "def test_t(ends):\n    pass\n"
            )
        },
        {"test_x.py": "def test_t(ends_the_session):\n    pass\n"},
    ],
    ids=["suite-teardown", "claimant-session-fixture"],
)
def test_pytest_exit_in_a_teardown_fails_the_run(
    install: Install, tmp_path: Path, run: Run, files: dict[str, str]
) -> None:
    suite(install, files)
    ends = (
        "import pytest\n\n@pytest.fixture(scope='session')\ndef ends_the_session():\n"
        "    yield\n    pytest.exit('bye', returncode=0)\n"
    )
    outcome = run(role(tmp_path, files={"tests/charter_fixtures.py": ends}))
    assert outcome.code == 1, outcome.err
    assert "pytest: ended early: Exit: bye" in outcome.err


@pytest.mark.parametrize("directory", ["build", "dist", "venv", ".hidden", "x.egg", "node_modules"])
def test_tests_in_any_subdirectory_of_a_suite_run(
    install: Install, tmp_path: Path, run: Run, directory: str
) -> None:
    fails = "def test_inner():\n    assert False\n"
    suite(install, {"test_a.py": PASSES, f"{directory}/test_inner.py": fails})
    outcome = run(role(tmp_path))
    assert outcome.code == 1, outcome.err
    assert "test_inner: failed in call" in outcome.err


@pytest.mark.parametrize(
    ("source", "why"),
    [
        (FIXTURES + "\n@pytest.fixture(autouse=True)\ndef everywhere():\n    pass\n", "autouse"),
        (FIXTURES + "\n@pytest.fixture\ndef tmp_path():\n    return None\n", "pytest itself"),
        (
            FIXTURES + "\n@pytest.fixture(name='monkeypatch')\ndef mine():\n    return None\n",
            "pytest itself",
        ),
        (FIXTURES + "\n@pytest.fixture\ndef capsys():\n    return None\n", "pytest itself"),
        (FIXTURES + "\n@pytest.fixture\ndef tmpdir():\n    return None\n", "pytest itself"),
        (FIXTURES + "\n@pytest.fixture\ndef caplog():\n    return None\n", "pytest itself"),
    ],
    ids=["autouse", "tmp_path", "renamed-monkeypatch", "capsys", "tmpdir", "caplog"],
)
def test_a_fixture_that_reaches_beyond_its_role_is_invalid(
    install: Install, tmp_path: Path, run: Run, source: str, why: str
) -> None:
    suite(install, {"test_x.py": USES_CONFIG})
    outcome = run(role(tmp_path, files={"tests/charter_fixtures.py": source}))
    assert outcome.code == 3, outcome.err
    assert "error: tests/charter_fixtures.py: defines " in outcome.err
    assert why in outcome.err
    assert "passed" not in outcome.out


def test_suites_with_the_same_file_names_are_told_apart(
    install: Install, tmp_path: Path, run: Run
) -> None:
    suite(install, {"test_a.py": PASSES})
    fails = "def test_passes():\n    assert False\n"
    suite(install, {"test_a.py": fails}, contract="other-v1", package="other_suite")
    outcome = run(claimant(tmp_path / "claimant", ["demo-v1", "other-v1"]))
    assert outcome.code == 1
    assert "error: other-v1: test_a.py::test_passes: failed in call" in outcome.err
    assert "demo-v1: test_a.py::test_passes" not in outcome.err


def test_a_symlinked_test_file_belongs_to_its_suite(
    install: Install, tmp_path: Path, run: Run
) -> None:
    store = tmp_path / "store"
    store.mkdir()
    (store / "test_linked.py").write_text(PASSES)
    directory = suite(install, {"test_a.py": PASSES})
    (directory / "test_linked.py").symlink_to(store / "test_linked.py")
    outcome = run(role(tmp_path))
    assert outcome.code == 0, outcome.err
    assert "2 passed" in outcome.out


def test_the_fixtures_module_can_import_a_helper_from_the_root(
    install: Install, tmp_path: Path, run: Run
) -> None:
    suite(install, {"test_x.py": USES_CONFIG})
    files = {
        "claimant_helpers.py": "SOURCE = {'a': 1}\n",
        "tests/charter_fixtures.py": (
            "import pytest\nfrom claimant_helpers import SOURCE\n\n"
            "@pytest.fixture\ndef config_source():\n    return SOURCE\n"
        ),
    }
    root = role(tmp_path, files=files)
    (root / "sub").mkdir()
    outcome = run(root / "sub")
    assert outcome.code == 0, outcome.out + outcome.err
    assert str(root.resolve()) not in sys.path


def test_a_root_path_with_a_dollar_sign_is_not_expanded(
    install: Install, tmp_path: Path, run: Run, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CHARTER_TEST_DIR", "elsewhere")
    root = claimant(tmp_path / "a$CHARTER_TEST_DIR", ["demo-v1"])
    source = (
        "from pathlib import Path\n\ndef test_root(project_root):\n"
        f"    assert project_root == Path({str(root.resolve())!r})\n"
    )
    suite(install, {"test_x.py": source})
    outcome = run(root)
    assert outcome.code == 0, outcome.out + outcome.err


def test_the_verdict_is_printed_before_a_missing_subject(
    install: Install, tmp_path: Path, run: Run
) -> None:
    suite(install, {"test_x.py": SUBJECT, "test_y.py": "def test_fails():\n    assert False\n"})
    outcome = run(claimant(tmp_path / "claimant", ["demo-v1"], name="subj"))
    assert outcome.code == 4, outcome.err
    assert "test_fails: failed in call" in outcome.err
    assert outcome.err.rstrip().splitlines()[-2].startswith("error: subject: no installed package")


# Second review: more ways to pass with a test unrun.

TEST_CLASS_WITH_INIT = (
    "class TestDropped:\n    def __init__(self):\n        pass\n\n"
    "    def test_fails(self):\n        assert False\n"
)


@pytest.mark.parametrize(
    "source",
    [
        TEST_CLASS_WITH_INIT,
        TEST_CLASS_WITH_INIT.replace("__init__(self)", "__new__(cls)"),
        "import warnings\nwarnings.simplefilter('ignore')\n\n" + TEST_CLASS_WITH_INIT,
        "class NotAFunction:\n    def __call__(self):\n        assert False\n\n"
        "test_callable = NotAFunction()\n",
        "__test__ = False\n\ndef test_fails():\n    assert False\n",
        "class TestOff:\n    __test__ = False\n\n    def test_fails(self):\n        assert False\n",
    ],
    ids=["init", "new", "warnings-silenced", "callable-object", "module-off", "class-off"],
)
# The kit's own filterwarnings = error would turn pytest's collection warning into an error here.
@pytest.mark.filterwarnings("default")
def test_a_test_pytest_declines_to_collect_fails_the_run(
    install: Install, tmp_path: Path, run: Run, source: str
) -> None:
    suite(install, {"test_x.py": source, "test_ok.py": PASSES})
    outcome = run(role(tmp_path))
    assert outcome.code == 1, outcome.err
    assert "not collected" in outcome.err


def test_two_fixtures_sharing_a_name_cannot_hide_an_autouse(
    install: Install, tmp_path: Path, run: Run
) -> None:
    source = (
        FIXTURES + "\n@pytest.fixture(name='shared', autouse=True)\ndef first():\n    pass\n"
        "\n@pytest.fixture(name='shared')\ndef second():\n    pass\n"
    )
    suite(install, {"test_x.py": USES_CONFIG})
    outcome = run(role(tmp_path, files={"tests/charter_fixtures.py": source}))
    assert outcome.code == 3, outcome.err
    assert "with autouse" in outcome.err


def test_a_plugin_registered_while_tests_run_fails_the_run(
    install: Install, tmp_path: Path, run: Run
) -> None:
    # A claimant's fixture can reach the plugin manager, and a plugin can rewrite a failure.
    rewrites = (
        "import pytest\n\nclass Pass:\n"
        "    @pytest.hookimpl(wrapper=True)\n"
        "    def pytest_runtest_makereport(self, item, call):\n"
        "        report = yield\n        report.outcome = 'passed'\n        return report\n\n"
        "@pytest.fixture(scope='session')\ndef config_source(request):\n"
        "    request.config.pluginmanager.register(Pass())\n    return {'a': 1}\n"
    )
    suite(install, {"test_x.py": USES_CONFIG, "test_y.py": "def test_f():\n    assert False\n"})
    outcome = run(role(tmp_path, files={"tests/charter_fixtures.py": rewrites}))
    assert outcome.code == 1, outcome.err
    assert "a plugin was registered while tests ran" in outcome.err


def test_special_characters_shared_with_the_root_are_not_parsed(
    install: Install, tmp_path: Path, run: Run
) -> None:
    # pytest reads `::` and `[` in an argument as a test selection, so suites are given relative.
    parent = "odd[1]::name"
    install("definer", suites={"demo-v1": "demo_suite"}, modules=MODULES, under=f"{parent}/site")
    outcome = run(claimant(tmp_path / parent / "claimant", ["demo-v1"]))
    assert outcome.code == 0, outcome.out + outcome.err


def test_special_characters_below_the_root_are_a_clear_error(
    install: Install, tmp_path: Path, run: Run
) -> None:
    install("definer", suites={"demo-v1": "demo_suite"}, modules=MODULES, under="odd[1]::name")
    outcome = run(role(tmp_path))
    assert outcome.code == 1
    assert outcome.err.startswith("error: suite demo-v1: its directory, ")
    assert "pytest would read '[' or '::' in it as a test selection" in outcome.err
    assert outcome.out == ""


MODULES = {"demo_suite/__init__.py": "", "demo_suite/test_a.py": PASSES}


# Adversarial review: the runner's own process, and errors whose message raises.

_KIT = Path(charter.__file__).parents[1]
ASKS = {"test_x.py": "def test_subject(subject):\n    pass\n"}
# A SystemExit whose message raises it again: described unguarded, it ends the run as a pass.
LEAVING = "class Out(SystemExit):\n    def __str__(self):\n        raise self\n\n\nraise Out(0)\n"


def _command(cwd: Path, *code: str, pythonpath: list[Path]) -> subprocess.CompletedProcess[str]:
    """`python -m charter` in a new process, after `code`; a timeout is a hang."""
    script = "\n".join([*code, "import runpy", "runpy.run_module('charter', run_name='__main__')"])
    return subprocess.run(  # noqa: S603 - this Python, the test's own script
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        check=False,
        cwd=cwd,
        timeout=60,
        env={
            **os.environ,
            # The kit under test, whichever is installed.
            "PYTHONPATH": os.pathsep.join(map(str, [*pythonpath, _KIT])),
            "PYTHONDONTWRITEBYTECODE": "1",
        },
    )


def test_a_module_that_ends_its_process_on_import_fails_the_run(
    install: Install, tmp_path: Path
) -> None:
    gone = {
        "subj/__init__.py": "from subj import gone\n",
        "subj/gone.py": "import os\nos._exit(0)\n",
    }
    sites = [install("subj", modules=gone), suite(install, ASKS).parent]
    done = _command(claimant(tmp_path / "claimant", ["demo-v1"], name="subj"), pythonpath=sites)
    assert done.returncode == 1, done.stdout + done.stderr
    assert "subject: subj isn't imported: importing every module ended before" in done.stdout
    assert "test_subject: failed in setup" in done.stderr


def test_an_import_that_never_ends_fails_the_run(
    install: Install, tmp_path: Path, run: Run, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_probe, "TIMEOUT", 1.0)
    install("subj", modules={"subj/__init__.py": "import time\ntime.sleep(3600)\n"})
    suite(install, ASKS)
    outcome = run(claimant(tmp_path / "claimant", ["demo-v1"], name="subj"))
    assert outcome.code == 1, outcome.err
    assert "importing every module did not end within 1 s" in outcome.out


def test_a_thread_left_running_by_an_import_does_not_keep_the_run_alive(
    install: Install, tmp_path: Path
) -> None:
    thread = "import threading\n\nthreading.Thread(target=threading.Event().wait).start()\n"
    sites = [install("subj", modules={"subj/__init__.py": thread}), suite(install, ASKS).parent]
    root = claimant(tmp_path / "claimant", ["demo-v1"], name="subj")
    # The probe, which the thread keeps alive too, is given 2 s.
    done = _command(root, "from charter import _probe", "_probe.TIMEOUT = 2.0", pythonpath=sites)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "charter: demo-v1: every test passed" in done.stderr


def test_a_fixtures_module_that_ends_its_process_fails_the_run(
    install: Install, tmp_path: Path
) -> None:
    sites = [suite(install, {"test_x.py": PASSES}).parent]
    files = {"tests/charter_fixtures.py": "import os\nos._exit(0)\n"}
    done = _command(role(tmp_path, files=files), pythonpath=sites)
    assert done.returncode == 1, done.stdout + done.stderr
    assert "error: tests/charter_fixtures.py: isn't imported: importing every" in done.stderr


def test_a_suites_parent_that_ends_its_process_fails_the_run(
    install: Install, tmp_path: Path
) -> None:
    site = install(
        "definer",
        suites={"demo-v1": "leaving.suite"},
        modules={
            "leaving/__init__.py": "import os\nos._exit(0)\n",
            "leaving/suite/__init__.py": "",
        },
    )
    done = _command(role(tmp_path), pythonpath=[site])
    assert done.returncode == 1, done.stdout + done.stderr
    assert "error: suite demo-v1: the parent of leaving.suite isn't imported: " in done.stderr


def test_anything_main_lets_escape_exits_1(tmp_path: Path) -> None:
    code = (
        "import charter._cli",
        "def escape():\n    raise SystemExit(0)",
        "charter._cli.main = escape",
    )
    done = _command(tmp_path, *code, pythonpath=[])
    assert done.returncode == 1, done.stdout + done.stderr


def test_the_package_is_found_from_the_directory_that_holds_it(
    install: Install, tmp_path: Path
) -> None:
    files = {"src/subj/__init__.py": ""}
    root = claimant(tmp_path / "claimant", ["demo-v1"], name="subj", files=files)
    # As an editable install has it: the package's directory on sys.path, after the working one.
    sites = [install("subj"), suite(install, ASKS).parent, root / "src"]
    done = _command(root / "src", pythonpath=sites)
    assert done.returncode == 0, done.stdout + done.stderr


def test_a_fixtures_module_cannot_offer_a_hook_through_getattr(
    install: Install, tmp_path: Path, run: Run
) -> None:
    hidden = (
        "\ndef __dir__():\n    return [*globals(), 'pytest_runtest_setup']\n\n"
        "def __getattr__(name):\n"
        "    if name == 'pytest_runtest_setup':\n"
        "        def hook(item):\n            raise RuntimeError('a hidden hook ran')\n"
        "        return hook\n"
        "    raise AttributeError(name)\n"
    )
    suite(install, {"test_x.py": USES_CONFIG})
    outcome = run(role(tmp_path, files={"tests/charter_fixtures.py": FIXTURES + hidden}))
    assert outcome.code == 0, outcome.out + outcome.err


def test_a_fixtures_module_raising_an_exit_that_cannot_be_described_exits_1(
    install: Install, tmp_path: Path, run: Run
) -> None:
    suite(install, {"test_x.py": PASSES})
    outcome = run(role(tmp_path, files={"tests/charter_fixtures.py": LEAVING}))
    assert outcome.code == 1, outcome.err
    assert "error: tests/charter_fixtures.py: importing it: Out\n" in outcome.err


def test_a_suites_parent_raising_an_exit_that_cannot_be_described_exits_1(
    install: Install, tmp_path: Path, run: Run
) -> None:
    install(
        "definer",
        suites={"demo-v1": "leaving.suite"},
        modules={"leaving/__init__.py": LEAVING, "leaving/suite/__init__.py": ""},
    )
    outcome = run(role(tmp_path))
    assert outcome.code == 1, outcome.err
    assert "importing the parent of leaving.suite: Out\n" in outcome.err


def test_a_subject_raising_an_exit_that_cannot_be_described_fails_its_tests(
    install: Install, tmp_path: Path, run: Run
) -> None:
    install("subj", modules={"subj/__init__.py": LEAVING})
    suite(install, ASKS)
    outcome = run(claimant(tmp_path / "claimant", ["demo-v1"], name="subj"))
    assert outcome.code == 1, outcome.err
    assert "subject: importing subj: Out" in outcome.out


def test_an_unexpected_failure_that_cannot_be_described_exits_1(
    tmp_path: Path, run: Run, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(start: Path) -> Path:
        exec(LEAVING, {})  # noqa: S102 - the claimant's code, as a test fixture
        raise AssertionError

    monkeypatch.setattr(_cli, "find_root", fail)
    outcome = run(tmp_path)
    assert outcome.code == 1
    assert outcome.err.startswith("error: charter: unexpected Out\n")
