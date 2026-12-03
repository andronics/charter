"""The verdict pytest's exit code doesn't give (design record 0002, decision 13).

pytest exits 0 when a suite collects nothing, when tests are deselected, under --co, on a
non-strict xpass, when a module-level skip drops a whole module (V6) and when pytest.exit(0) ends
the session, so every report is counted.
"""

import os
import warnings
from collections.abc import Generator
from pathlib import Path

import pytest

# Suites outside the claimant's root can share node ids (`test_a.py::test_t`), so a test is known
# by its file's place relative to the root as well: pytest's `location[0]`.
Key = tuple[str, str]


class Tally:
    """A pytest plugin counting what each claimed suite collected and what passed."""

    def __init__(self, suites: dict[str, Path]) -> None:
        self.suites = suites
        self.collected: dict[str, set[Key]] = {name: set() for name in suites}
        self.owners: dict[Key, list[str]] = {}
        self.passed: set[Key] = set()
        # Tests with a reason of their own, and whether one failed: what verdict() needn't repeat.
        self.explained: set[Key] = set()
        self.test_failed = False
        self.problems: list[str] = []
        self.interrupted = False
        self.running = False

    def owners_of(self, path: Path) -> list[str]:
        """The suites whose directory holds `path`, its own symlink not followed."""
        # uv's link-mode=symlink installs each file as a link into its cache, so the file's own
        # link is left alone; the directories above it are resolved on both sides.
        place = path.parent.resolve() / path.name
        unresolved = Path(os.path.abspath(path))
        return [
            name
            for name, root in self.suites.items()
            if place.is_relative_to(root.resolve())
            or unresolved.is_relative_to(os.path.abspath(root))
        ]

    def _label(self, names: list[str], nodeid: str) -> str:
        return f"{', '.join(names)}: {nodeid}" if names else nodeid

    def pytest_deselected(self, items: list[pytest.Item]) -> None:
        self.problems += [
            f"{self._label(self.owners_of(item.path), item.nodeid)}: deselected" for item in items
        ]

    @pytest.hookimpl(wrapper=True)
    def pytest_make_collect_report(
        self, collector: pytest.Collector
    ) -> Generator[None, pytest.CollectReport, pytest.CollectReport]:
        report = yield
        # A module-level skip or importorskip is a skipped collection report, and pytest exits 0.
        if report.outcome != "passed":
            label = self._label(self.owners_of(collector.path), report.nodeid or "session")
            self.problems.append(f"{label}: {report.outcome} while collecting")
        elif isinstance(collector, pytest.Module | pytest.Class) and not report.result:
            # pytest drops a Test* class with __init__ or __new__, and a module or class with
            # `__test__ = False`, with at most a warning, which a suite can silence.
            label = self._label(self.owners_of(collector.path), report.nodeid)
            self.problems.append(f"{label}: not collected: it holds no test pytest will run")
        return report

    @pytest.hookimpl(wrapper=True)
    def pytest_pycollect_makeitem(
        self, collector: pytest.Module | pytest.Class, name: str, obj: object
    ) -> Generator[None, object, object]:
        result = yield
        # pytest drops a Test* class with __init__ or __new__, or a test_* callable that isn't a
        # function, with only a warning, which a suite's own warnings filter can silence.
        if not result and (collector.istestclass(obj, name) or collector.istestfunction(obj, name)):
            label = self._label(self.owners_of(collector.path), f"{collector.nodeid}::{name}")
            self.problems.append(f"{label}: not collected (see pytest's collection warning)")
        return result

    def pytest_warning_recorded(
        self, warning_message: warnings.WarningMessage, when: str, nodeid: str
    ) -> None:
        if when == "collect" and issubclass(
            warning_message.category, pytest.PytestCollectionWarning
        ):
            self.problems.append(
                f"{nodeid or 'collection'}: not collected: {warning_message.message}"
            )

    @pytest.hookimpl(tryfirst=True)
    def pytest_runtestloop(self, session: pytest.Session) -> None:
        self.running = True

    def pytest_plugin_registered(self, plugin: object, manager: pytest.PytestPluginManager) -> None:
        # A claimant's fixture can reach the plugin manager, and a plugin's hook could turn a fail
        # into a pass before this tally sees the report. pytest registers none while tests run.
        if self.running:
            name = manager.get_name(plugin) or type(plugin).__name__
            self.problems.append(f"pytest: a plugin was registered while tests ran: {name}")

    def pytest_collection_finish(self, session: pytest.Session) -> None:
        for item in session.items:
            key = (item.location[0], item.nodeid)
            owners = self.owners_of(item.path)
            self.owners[key] = owners
            if not owners:
                self.problems.append(f"{item.nodeid}: outside every claimed suite")
            for name in owners:
                self.collected[name].add(key)

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        key = (report.location[0], report.nodeid)
        label = self._label(self.owners.get(key, []), report.nodeid)
        if report.outcome == "failed":
            self.test_failed = True
        if hasattr(report, "wasxfail"):
            reason = "xfail or xpass"
        elif report.outcome != "passed":
            reason = f"{report.outcome} in {report.when}"
        else:
            if report.when == "call":
                self.passed.add(key)
            return
        self.explained.add(key)
        self.problems.append(f"{label}: {reason}")

    def pytest_keyboard_interrupt(self, excinfo: pytest.ExceptionInfo[BaseException]) -> None:
        # pytest.exit() calls this hook too, and a subclass isn't Ctrl-C: only the exact type is.
        if excinfo.type is KeyboardInterrupt:
            self.interrupted = True
        else:
            # pytest.exit(returncode=0) in a teardown ends the session after every call passed.
            self.problems.append(f"pytest: ended early: {excinfo.typename}: {excinfo.value}")

    def verdict(self, exit_code: int) -> list[str]:
        """Every reason the run fails, each `<what failed>: <why>`; empty means it passes."""
        reasons = list(self.problems)
        # pytest exits 1 because a test failed, which is already a reason; any other code, or a 1
        # with no failed test, says something of its own.
        if exit_code != 0 and not (exit_code == pytest.ExitCode.TESTS_FAILED and self.test_failed):
            reasons.append(f"pytest: exited {exit_code}")
        for name, keys in self.collected.items():
            if not keys:
                reasons.append(f"{name}: collected nothing")
            reasons += [
                f"{name}: {nodeid}: no passing call"
                for _, nodeid in sorted(keys - self.passed - self.explained)
            ]
        return reasons
