"""Clause 3: the version is SemVer and at least 1.0.0 (design records 0001 and 0002).

In Python that is a PEP 440 version whose release part is exactly three integers, the first at least
1, with any pre, post, dev or local suffix and no epoch. Exactly `0.0.0` passes as unreleased. The
version is the installed distribution's; a static `[project] version` must be the same one. That a
change failing a test from the previous major is released as a major is left to review.
"""

import re
from pathlib import Path

from charter._discovery import Project
from charter._manifest import read_pyproject
from charter.suite._source import Finding

_UNRELEASED = "0.0.0"
# PEP 440's own pattern (its appendix B), less the surrounding whitespace.
_PEP440 = re.compile(
    r"v?(?:(?P<epoch>[0-9]+)!)?(?P<release>[0-9]+(?:\.[0-9]+)*)"
    r"(?:[-_.]?(?P<pre>alpha|a|beta|b|preview|pre|c|rc)[-_.]?(?P<pre_n>[0-9]+)?)?"
    r"(?P<post>-(?P<post_n1>[0-9]+)|[-_.]?(?:post|rev|r)[-_.]?(?P<post_n2>[0-9]+)?)?"
    r"(?P<dev>[-_.]?dev[-_.]?(?P<dev_n>[0-9]+)?)?"
    r"(?:\+(?P<local>[a-z0-9]+(?:[-_.][a-z0-9]+)*))?",
    re.IGNORECASE | re.ASCII,
)
_PRE = {"alpha": "a", "beta": "b", "c": "rc", "pre": "rc", "preview": "rc"}


def _normalised(version: str) -> object:
    """What two spellings of a version share, or the string itself if it isn't one.

    The release is not zero-padded: `1.0` and `1.0.0` differ here.
    """
    match = _PEP440.fullmatch(version)
    if match is None:
        return version
    pre = (match["pre"] or "").lower()
    local = match["local"]
    return (
        int(match["epoch"] or 0),
        tuple(map(int, match["release"].split("."))),
        (_PRE.get(pre, pre), int(match["pre_n"] or 0)) if pre else None,
        int(match["post_n1"] or match["post_n2"] or 0) if match["post"] else None,
        int(match["dev_n"] or 0) if match["dev"] else None,
        # PEP 440 compares a numeric local part as a number: `001` is `1`.
        tuple(int(p) if p.isdigit() else p for p in re.split(r"[-_.]", local.lower()))
        if local
        else None,
    )


def _refused(version: str) -> str | None:
    if version == _UNRELEASED:
        return None
    match = _PEP440.fullmatch(version)
    release = match["release"].split(".") if match and not match["epoch"] else []
    if len(release) != 3:
        return f"version {version!r} is not SemVer: three integers, with any PEP 440 suffix"
    if int(release[0]) < 1:
        return (
            f"version {version!r} is below 1.0.0: release 1.0.0 first (only exactly"
            f" {_UNRELEASED} passes, as unreleased)"
        )
    return None


def check_version(root: Path, project: Project) -> list[Finding]:
    """The installed version, and that a static one in pyproject.toml is the same."""
    path = root / "pyproject.toml"
    # get_all: reading a missing key with [] warns, and will raise.
    values = project.distribution.metadata.get_all("Version")
    if not values:
        return [Finding(path, 1, 3, "the installed distribution has no version: run uv sync")]
    installed = str(values[0])
    static = read_pyproject(root)["project"].get("version")
    if static is not None and _normalised(str(static)) != _normalised(installed):
        message = (
            f"[project] version is {str(static)!r} but the installed distribution's is"
            f" {installed!r}: run uv sync"
        )
        return [Finding(path, 1, 3, message)]
    refused = _refused(installed)
    return [Finding(path, 1, 3, refused)] if refused else []


def test_the_version_is_semver_and_at_least_1_0_0_once_released(
    project_root: Path, project: Project
) -> None:
    findings = check_version(project_root, project)
    assert not findings, "\n".join(map(str, findings))
