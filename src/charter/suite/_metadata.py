"""What a distribution's metadata requires, read without `packaging` (design record 0001, clause 8).

A requirement's version is not read, and of its marker only `extra` is decided: every platform
and Python version counts. A marker that can't be parsed counts as one that may hold, the
stricter reading for the cycle check.
"""

import re
from dataclasses import dataclass, field
from importlib.metadata import Distribution

from charter._discovery import Project

_NAME = re.compile(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:\[([^\]]*)\])?")
_TOKEN = re.compile(
    r"\s*(\(|\)|===|==|!=|<=|>=|~=|<|>|not\s+in\b|in\b|and\b|or\b|'[^']*'|\"[^\"]*\""
    r"|[A-Za-z_][A-Za-z0-9_.]*)"
)
_COMPARISONS = frozenset({"===", "==", "!=", "<=", ">=", "~=", "<", ">", "in", "not in"})

# Three-valued: a comparison of anything but `extra` may go either way.
type Truth = bool | None


class _Unreadable(Exception):
    """A marker this reader can't parse."""


@dataclass(frozen=True)
class Requirement:
    """One `Requires-Dist` entry: the name as written, its marker, and the extras it requests."""

    name: str
    marker: str
    extras: frozenset[str] = field(default_factory=frozenset)

    @property
    def key(self) -> str:
        return normalised(self.name)

    @property
    def extra_gated(self) -> bool:
        """Whether only an extra brings it: its marker can't hold with no extra requested."""
        return _holds(self.marker, "") is False

    def active(self, extras: frozenset[str]) -> bool:
        """Whether its marker may hold when the distribution is installed with `extras`."""
        return any(_holds(self.marker, extra) is not False for extra in {"", *extras})


def normalised(name: str) -> str:
    """A distribution's or extra's name as PEP 503 and 685 compare it, `_` as the separator."""
    return re.sub(r"[-_.]+", "_", name.lower())


def parse_requirement(line: str) -> Requirement | None:
    match = _NAME.match(line)
    if match is None:
        return None
    extras = frozenset(normalised(e.strip()) for e in (match[2] or "").split(",") if e.strip())
    _, _, marker = line.partition(";")
    return Requirement(match[1], marker.strip(), extras)


def requirements(distribution: Distribution) -> list[Requirement]:
    """Every `Requires-Dist` of `distribution` whose name can be read."""
    return [r for r in map(parse_requirement, distribution.requires or ()) if r is not None]


def declared_requirements(project: Project) -> list[Requirement]:
    """What the module declares, every extra included, but not its own name (`demo[fast]`)."""
    own = normalised(project.distribution.metadata["Name"])
    return [r for r in requirements(project.distribution) if r.key != own]


def _holds(marker: str, extra: str) -> Truth:
    """Whether `marker` holds with `extra` requested ("" for none): True, False or maybe (None)."""
    if not marker:
        return True
    tokens: list[str] = []
    position = 0
    while position < len(marker):
        match = _TOKEN.match(marker, position)
        if match is None:
            if marker[position:].strip():
                return None
            break
        tokens.append(re.sub(r"\s+", " ", match[1]))
        position = match.end()
    try:
        value, rest = _or(tokens, normalised(extra) if extra else "")
    except _Unreadable:
        return None
    return value if not rest else None


def _or(tokens: list[str], extra: str) -> tuple[Truth, list[str]]:
    value, tokens = _and(tokens, extra)
    while tokens[:1] == ["or"]:
        right, tokens = _and(tokens[1:], extra)
        value = True if True in (value, right) else False if value is right is False else None
    return value, tokens


def _and(tokens: list[str], extra: str) -> tuple[Truth, list[str]]:
    value, tokens = _expression(tokens, extra)
    while tokens[:1] == ["and"]:
        right, tokens = _expression(tokens[1:], extra)
        value = False if False in (value, right) else True if value is right is True else None
    return value, tokens


def _expression(tokens: list[str], extra: str) -> tuple[Truth, list[str]]:
    if tokens[:1] == ["("]:
        value, tokens = _or(tokens[1:], extra)
        if tokens[:1] != [")"]:
            raise _Unreadable
        return value, tokens[1:]
    if len(tokens) < 3 or tokens[1] not in _COMPARISONS:
        raise _Unreadable
    left, operator, right = tokens[:3]
    for side in (left, right):
        if side in ("(", ")", "and", "or", *_COMPARISONS):
            raise _Unreadable
    if operator in ("==", "!=", "===") and "extra" in (left, right):
        other = right if left == "extra" else left
        if other[:1] in ("'", '"'):
            equal = normalised(other[1:-1]) == extra if other[1:-1] else extra == ""
            return equal if operator != "!=" else not equal, tokens[3:]
    return None, tokens[3:]
