"""The verdict pytest's exit code doesn't give (design record 0002, decision 13).

pytest exits 0 when a suite collects nothing, when tests are deselected, under --co, on a
non-strict xpass and when a module-level skip drops a whole module (V6), so every report is counted.
"""

from pathlib import Path

import pytest


class Tally:
    """A pytest plugin counting what each claimed suite collected and what passed."""

    def __init__(self, suites: dict[str, Path]) -> None:
        self.suites = {name: directory.resolve() for name, directory in suites.items()}
        self.collected: dict[str, set[str]] = {name: set() for name in suites}
        self.passed: set[str] = set()
        self.problems: list[str] = []
        self.interrupted = False

    def pytest_deselected(self, items: list[pytest.Item]) -> None:
        self.problems += [f"{item.nodeid}: deselected" for item in items]

    def pytest_collectreport(self, report: pytest.CollectReport) -> None:
        # A module-level skip or importorskip is a skipped collection report, and pytest exits 0.
        if report.outcome != "passed":
            self.problems.append(f"{report.nodeid or 'session'}: {report.outcome} while collecting")

    def pytest_collection_finish(self, session: pytest.Session) -> None:
        for item in session.items:
            path = item.path.resolve()
            owners = [name for name, root in self.suites.items() if path.is_relative_to(root)]
            if not owners:
                self.problems.append(f"{item.nodeid}: outside every claimed suite")
            for name in owners:
                self.collected[name].add(item.nodeid)

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        if hasattr(report, "wasxfail"):
            self.problems.append(f"{report.nodeid}: xfail or xpass")
        elif report.outcome != "passed":
            self.problems.append(f"{report.nodeid}: {report.outcome} in {report.when}")
        elif report.when == "call":
            self.passed.add(report.nodeid)

    def pytest_keyboard_interrupt(self, excinfo: pytest.ExceptionInfo[BaseException]) -> None:
        # pytest.exit() calls this hook too, and a subclass isn't Ctrl-C: only the exact type is.
        self.interrupted = excinfo.type is KeyboardInterrupt

    def verdict(self, exit_code: int) -> list[str]:
        """Every reason the run fails, each `<what failed>: <why>`; empty means it passes."""
        reasons = list(self.problems)
        if exit_code != 0:
            reasons.append(f"pytest: exited {exit_code}")
        for name, ids in self.collected.items():
            if not ids:
                reasons.append(f"{name}: collected nothing")
            reasons += [f"{nodeid}: no passing call" for nodeid in sorted(ids - self.passed)]
        return reasons
