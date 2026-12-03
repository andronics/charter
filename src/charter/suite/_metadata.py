"""What a distribution's metadata requires, read without `packaging` (design record 0001, clause 8).

A requirement's version and markers are not evaluated: every extra and platform counts, and only
whether a marker mentions `extra` is read.
"""

import re
from dataclasses import dataclass
from importlib.metadata import Distribution

from charter._discovery import Project

_NAME = re.compile(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)")
_EXTRA = re.compile(r"\bextra\b")


@dataclass(frozen=True)
class Requirement:
    """One `Requires-Dist` entry: the name as written, normalised, and its marker if any."""

    name: str
    marker: str

    @property
    def key(self) -> str:
        return normalised(self.name)

    @property
    def extra_gated(self) -> bool:
        """Whether only an extra brings it: its marker mentions `extra`."""
        return bool(_EXTRA.search(self.marker))


def normalised(name: str) -> str:
    """A distribution's name as PEP 503 compares it, with `_` for the separator."""
    return re.sub(r"[-_.]+", "_", name.lower())


def requirements(distribution: Distribution) -> list[Requirement]:
    """Every `Requires-Dist` of `distribution` whose name can be read."""
    found = []
    for line in distribution.requires or ():
        match = _NAME.match(line)
        if match is None:
            continue
        _, _, marker = line.partition(";")
        found.append(Requirement(match[1], marker.strip()))
    return found


def declared_requirements(project: Project) -> list[Requirement]:
    """What the module declares, every extra included, but not its own name (`demo[fast]`)."""
    own = normalised(project.distribution.metadata["Name"])
    return [r for r in requirements(project.distribution) if r.key != own]
