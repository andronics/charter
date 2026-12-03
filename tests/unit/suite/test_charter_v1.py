"""End to end: `python -m charter` runs the real charter-v1 suite against a built claimant."""

from pathlib import Path

from tests.unit.conftest import Run
from tests.unit.suite.builder import FILES, INIT, RECORD, built


def test_the_conforming_claimant_passes_with_no_skips(tmp_path: Path, run: Run) -> None:
    with built(tmp_path / "claimant") as root:
        outcome = run(root)
    assert outcome.code == 0, outcome.out + outcome.err
    assert "14 passed" in outcome.out
    assert "skipped" not in outcome.out
    assert "charter: charter-v1: every test passed" in outcome.err


def test_a_violating_claimant_fails_with_each_finding(tmp_path: Path, run: Run) -> None:
    patch = {INIT: FILES[INIT] + "\nimport atexit\n", RECORD: None}
    with built(tmp_path / "claimant", patch) as root:
        outcome = run(root)
    assert outcome.code == 1, outcome.out + outcome.err
    assert "clause 7: imports atexit" in outcome.out
    assert "clause 1: no such file" in outcome.out
    assert "test_nothing_is_released_in_del_or_an_exit_hook: failed in call" in outcome.err
    assert "test_the_scope_record_exists: failed in call" in outcome.err
    assert "12 passed" in outcome.out
