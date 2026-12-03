import subprocess
import sys
from importlib.metadata import entry_points, requires


def test_pytest_is_a_run_time_dependency_with_the_floor_the_runner_needs() -> None:
    # 8.4 is the first release with --disable-plugin-autoload.
    assert "pytest>=8.4" in (requires("charter") or [])


def test_the_charter_suite_is_offered_by_entry_point() -> None:
    offered = entry_points(group="charter.suites", name="charter-v1")
    assert [(point.value, point.dist and point.dist.name) for point in offered] == [
        ("charter.suite", "charter")
    ]


def test_importing_charter_loads_neither_pytest_nor_the_suite() -> None:
    # A new interpreter: this one has pytest loaded already.
    code = (
        "import sys, charter; "
        "print(sorted({'pytest', '_pytest', 'charter.suite'} & set(sys.modules))); "
        "import charter.suite; print(charter.suite.__doc__ is not None)"
    )
    run = subprocess.run(  # noqa: S603  # our own interpreter and a literal
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )
    assert run.stdout.split("\n")[:2] == ["[]", "True"]
