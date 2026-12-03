"""The reviewer's checklist covers what charter-v1's suite leaves to review (design record 0001)."""

import re
from itertools import groupby
from pathlib import Path

CHECKLIST = Path(__file__).parents[3] / "docs" / "charter-v1-review.md"
_ITEM = re.compile(r"^- \[ \] \*\*R([0-9]+)\.([0-9]+)\*\* \S", re.MULTILINE)


def items() -> list[tuple[int, int]]:
    return [(int(c), int(n)) for c, n in _ITEM.findall(CHECKLIST.read_text(encoding="utf-8"))]


def test_every_clause_has_a_line() -> None:
    assert {clause for clause, _ in items()} == set(range(1, 11))


def test_each_clauses_ids_count_from_one_in_order() -> None:
    # Reviews cite the ids, so none is repeated.
    found = items()
    assert found == sorted(found)
    for _, group in groupby(found, key=lambda item: item[0]):
        numbers = [number for _, number in group]
        assert numbers == list(range(1, len(numbers) + 1))
