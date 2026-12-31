# SPDX-License-Identifier: Apache-2.0
"""Whether this checkout is the release a tag names, and that release's notes.

``python -m scripts.release v0.8.0a0`` prints the changelog's section for the
tag, as a GitHub release shows it, or says what does not fit and exits 1: the
tag, ``waldiez/_version.py`` and ``@waldiez/react``'s ``package.json`` must be
the same version, and the changelog must have the version's section, dated, and
its link at the end (``## [0.8.0a0] - 2027-01-31``, ``[0.8.0a0]: <address>``,
as Keep a Changelog has them). With no tag it is a rehearsal: the version is
the checkout's own, and its notes are what ``## [Unreleased]`` has until the
version has a section of its own.

``python -m scripts.release --channel``, given the repository's tags (one a line),
prints the npm tag the checkout's version goes out under (`channel`).
"""

import json
import re
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import cast

from waldiez import __version__

ROOT = Path(__file__).parent.parent
REPOSITORY = "https://github.com/waldiez/waldiez"
#: How npm writes what Python writes as a suffix: ``0.8.0a1`` is ``0.8.0-alpha.1`` there.
STAGES = {"a": "alpha", "b": "beta", "rc": "rc"}
VERSION = re.compile(r"(\d+\.\d+\.\d+)(?:(a|b|rc)(\d+))?")
#: A full release's version.
FULL = re.compile(r"\d+\.\d+\.\d+")
#: A section's heading: its version (or ``Unreleased``) in brackets, then `` - `` and its date.
HEADING = re.compile(r"^## \[([^\]\n]+)\](?: - (.+))?$", re.MULTILINE)
#: A link's address, as the changelog ends with one for each version: ``[0.8.0a0]: https://…``.
LINK = re.compile(r"^\[([^\]\n]+)\]: \S+$", re.MULTILINE)
#: The section of what is not released yet.
UNRELEASED = "Unreleased"
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
#: A Markdown link to a file of the repository, which a release's page has none of beside it.
BESIDE = re.compile(r"\]\((?!https?://|#)([^)\s]+)\)")


def npm_version(version: str) -> str:
    """``version`` as npm writes it. Raises ValueError for one that npm could not have."""
    match = VERSION.fullmatch(version)
    if match is None:
        message = f"{version}: not a version like 0.8.0, 0.8.0a1, 0.8.0b1 or 0.8.0rc1"
        raise ValueError(message)
    release, stage, number = cast("tuple[str, str | None, str | None]", match.groups())
    return release if stage is None else f"{release}-{STAGES[stage]}.{number}"


def channel(version: str, tags: Iterable[str]) -> str:
    """What npm offers ``version`` as, ``tags`` being those of the releases there are.

    ``latest`` for the newest full release, ``next`` for a pre-release, and for a fix to an
    older line that line's own (``release-0.8``), so nobody is moved back to it.
    """
    match = VERSION.fullmatch(version)
    if match is None or match.group(2) is not None:
        return "next"
    mine = _numbers(version)
    released = [tag.strip().removeprefix("v") for tag in tags]
    if all(_numbers(each) <= mine for each in released if FULL.fullmatch(each) is not None):
        return "latest"
    return f"release-{mine[0]}.{mine[1]}"


def _numbers(release: str) -> tuple[int, ...]:
    return tuple(int(number) for number in release.split("."))


def section(changelog: str, version: str) -> tuple[str | None, str] | None:
    """The date the changelog's heading for ``version`` gives (None: none), and the text under it.

    The text goes up to the next heading, or to the links the changelog ends with.
    """
    headings = list(HEADING.finditer(changelog))
    for index, heading in enumerate(headings):
        if heading.group(1) == version:
            following = headings[index + 1 :]
            end = following[0].start() if following != [] else len(changelog)
            lines = changelog[heading.end() : end].strip().split("\n")
            while lines != [] and (LINK.fullmatch(lines[-1]) is not None or lines[-1] == ""):
                _ = lines.pop()
            return cast("str | None", heading.group(2)), "\n".join(lines)
    return None


def problems(tag: str | None, version: str, package: str, changelog: str) -> list[str]:
    """What keeps this from being the release of ``tag`` (None: of any)."""
    found: list[str] = []
    if tag not in {None, f"v{version}"}:
        found.append(f"the tag is {tag}, and waldiez/_version.py says {version}")
    if package != npm_version(version):
        found.append(f"package.json says {package}: it should be {npm_version(version)}")
    about = section(changelog, version)
    if tag is None:
        if about is None and section(changelog, UNRELEASED) is None:
            found.append(f"CHANGELOG.md has no section '## [{UNRELEASED}]' nor '## [{version}]'")
        return found
    if about is None:
        found.append(
            f"CHANGELOG.md has no section '## [{version}] - <date>': name [{UNRELEASED}] so"
        )
    elif about[0] is None or DATE.fullmatch(about[0]) is None:
        found.append(f"CHANGELOG.md gives {version} no date, as in '## [{version}] - 2027-01-31'")
    if version not in {link.group(1) for link in LINK.finditer(changelog)}:
        found.append(
            f"CHANGELOG.md ends with no link for [{version}], as in "
            f"'[{version}]: {REPOSITORY}/releases/tag/v{version}'"
        )
    return found


def notes(changelog: str, version: str) -> str:
    """The release's text: its section, each link to a file here made an address at its tag.

    Until the version has a section of its own (a rehearsal), Unreleased's.
    """
    about = section(changelog, version)
    if about is None:
        about = section(changelog, UNRELEASED)
    text = "" if about is None else about[1]
    return BESIDE.sub(rf"]({REPOSITORY}/blob/v{version}/\1)", text)


def main(args: list[str]) -> int:
    """Print the notes for the tag given, or what is wrong; the exit code."""
    if args == ["--channel"]:
        print(channel(__version__, sys.stdin))  # noqa: T201  # a script's output
        return 0
    manifest = (ROOT / "frontend" / "react" / "package.json").read_text("utf-8")
    package = cast("dict[str, str]", json.loads(manifest))["version"]
    changelog = (ROOT / "CHANGELOG.md").read_text("utf-8")
    wrong = problems(args[0] if args != [] else None, __version__, package, changelog)
    for problem in wrong:
        print(problem, file=sys.stderr)  # noqa: T201  # a script's output
    if wrong == []:
        print(notes(changelog, __version__))  # noqa: T201  # and here
    return 0 if wrong == [] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
