"""Requirements from metadata: names, requested extras, and whether only an extra brings one."""

import pytest

from charter.suite._metadata import Requirement, parse_requirement


@pytest.mark.parametrize(
    ("line", "name", "extras", "marker"),
    [
        ("a", "a", frozenset(), ""),
        ("My.Lib [Fast, b_c] (>=1) ; extra == 'x'", "My.Lib", {"fast", "b_c"}, "extra == 'x'"),
        ("a[]>=2", "a", frozenset(), ""),
    ],
)
def test_a_requirement_keeps_its_name_requested_extras_and_marker(
    line: str, name: str, extras: frozenset[str], marker: str
) -> None:
    assert parse_requirement(line) == Requirement(name, marker, frozenset(extras))


@pytest.mark.parametrize(
    ("marker", "gated"),
    [
        ("", False),
        ("sys_platform == 'win32'", False),
        ("extra == 'x'", True),
        ('"x" == extra', True),
        ("extra == 'x' and python_version >= '3'", True),
        ("(extra == 'x' or extra == 'y') and sys_platform == 'linux'", True),
        ("extra != 'x'", False),
        ("python_version >= '3' or extra == 'x'", False),
        ("extra == 'x' or extra == ''", False),
        ("not ((", False),  # unreadable: followed, as the stricter reading
        ("extra in 'x y'", False),  # not decided here: followed too
        ("extra == 'x' $", False),
        ("(extra == 'x'", False),
        ("extra == and", False),
        ("extra == 'x' extra", False),
    ],
)
def test_only_a_marker_that_cant_hold_without_an_extra_is_gated(marker: str, gated: bool) -> None:
    assert Requirement("a", marker).extra_gated is gated


@pytest.mark.parametrize(
    ("marker", "extras", "active"),
    [
        ("extra == 'plugins'", {"plugins"}, True),
        ("extra == 'Plug.Ins'", {"plug_ins"}, True),
        ("extra == 'plugins'", {"other"}, False),
        ("extra == 'plugins'", set(), False),
        ("sys_platform == 'win32'", set(), True),
    ],
)
def test_a_requested_extra_activates_the_edges_it_gates(
    marker: str, extras: set[str], active: bool
) -> None:
    assert Requirement("a", marker).active(frozenset(extras)) is active
