# SPDX-License-Identifier: Apache-2.0
"""Whether this checkout is the release a tag names, and that release's notes.

``python -m scripts.release v0.8.0a0`` prints the changelog's section for the
tag, as a GitHub release shows it, or says what does not fit and exits 1: the
tag, ``waldiez/_version.py`` and ``@waldiez/react``'s ``package.json`` must be
the same version, and the section must have its date. With no tag it is a
rehearsal: the version is the checkout's own, and may have no date yet.
"""

import json
import re
import sys
from pathlib import Path
from typing import cast

from waldiez import __version__

ROOT = Path(__file__).parent.parent
REPOSITORY = "https://github.com/waldiez/waldiez"
#: How npm writes what Python writes as a suffix: ``0.8.0a1`` is ``0.8.0-alpha.1`` there.
STAGES = {"a": "alpha", "b": "beta", "rc": "rc"}
VERSION = re.compile(r"(\d+\.\d+\.\d+)(?:(a|b|rc)(\d+))?")
#: A section's heading: its version, then its date, or what stands there until it has one.
HEADING = re.compile(r"^## (\S+) \((.+)\)$", re.MULTILINE)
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


def section(changelog: str, version: str) -> tuple[str, str] | None:
    """What the changelog's heading for ``version`` has for a date, and the text under it."""
    headings = list(HEADING.finditer(changelog))
    for index, heading in enumerate(headings):
        if heading.group(1) == version:
            following = headings[index + 1 :]
            end = following[0].start() if following != [] else len(changelog)
            return cast("str", heading.group(2)), changelog[heading.end() : end].strip()
    return None


def problems(tag: str | None, version: str, package: str, changelog: str) -> list[str]:
    """What keeps this from being the release of ``tag`` (None: of any)."""
    found: list[str] = []
    if tag not in {None, f"v{version}"}:
        found.append(f"the tag is {tag}, and waldiez/_version.py says {version}")
    if package != npm_version(version):
        found.append(f"package.json says {package}: it should be {npm_version(version)}")
    about = section(changelog, version)
    if about is None:
        found.append(f"CHANGELOG.md has no section '## {version} (date)'")
    elif tag is not None and DATE.fullmatch(about[0]) is None:
        found.append(f"CHANGELOG.md gives {version} no date, as in '## {version} (2027-01-31)'")
    return found


def notes(changelog: str, version: str) -> str:
    """The release's text: its section, each link to a file here made an address at its tag."""
    about = section(changelog, version)
    text = "" if about is None else about[1]
    return BESIDE.sub(rf"]({REPOSITORY}/blob/v{version}/\1)", text)


def main(args: list[str]) -> int:
    """Print the notes for the tag given, or what is wrong; the exit code."""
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
