# SPDX-License-Identifier: Apache-2.0
"""The guide's pages say what is so: their flows load, their commands are the CLI's.

Each fenced ``json`` block that is a whole flow (it says ``"schema"``) must load
with no warning; each ``waldiez`` command in a ``sh`` block must name a command
the CLI has, options that command takes, and ``.waldiez`` files the repository
holds. Each link's ``#anchor`` must be a heading of the page it leads to, as
GitHub (and so PyPI) names it and as the docs site does. A page that drifts
from the code fails here, not in a reader's terminal.
"""

import json
import re
import shlex
from collections import Counter
from pathlib import Path
from typing import TYPE_CHECKING, cast

import pytest
import typer
from markdown.extensions.toc import slugify
from typer.core import TyperGroup

from waldiez.cli.app import app
from waldiez.flow import load

if TYPE_CHECKING:
    from waldiez.flow.model import JsonObject

ROOT = Path(__file__).resolve().parents[1]
PAGES = sorted((ROOT / "docs").glob("*.md"))
#: Each example's page, its README.
READMES = sorted((ROOT / "examples").glob("*/README.md"))
#: What someone reads before anything else, on GitHub, PyPI and npm.
FRONT = [ROOT / "README.md", ROOT / "CHANGELOG.md", ROOT / "CONTRIBUTING.md"]
#: The flows a page has its reader make, rather than find in the repository.
MADE = {"support-desk.waldiez", "flow.waldiez"}
#: A Markdown link's path, or a picture's, to a file of the repository.
LINK = re.compile(r"""(?:\]\(|src="|srcset=")(?!https?://|#)([^)"#\s]+)""")
#: A Markdown image's path: ``![what it shows](path)``.
IMAGE = re.compile(r"!\[[^\]]+\]\(([^)\s]+)\)")
FENCE = re.compile(r"^```(\w+)\n(.*?)^```", re.MULTILINE | re.DOTALL)
#: Every page a link with an ``#anchor`` may be in, or lead to.
ANCHORED = [
    *FRONT,
    *PAGES,
    *READMES,
    *(ROOT / p / "README.md" for p in ("examples", "frontend/react")),
]
#: A link to a heading: ``[text](page.md#heading)``, or ``(#heading)`` on the same page.
ANCHOR = re.compile(r"\]\((?!https?://)([^)#\s]*)#([^)\s]+)\)")
#: Any fenced block, whatever its language: its ``#`` lines are no headings.
ANY_FENCE = re.compile(r"^```.*?^```", re.MULTILINE | re.DOTALL)
HEADING = re.compile(r"^#{1,6} +(.+?) *#*$", re.MULTILINE)


def blocks(page: Path, language: str) -> list[str]:
    """The text of each fenced block of ``language`` in ``page``."""
    found = FENCE.finditer(page.read_text("utf-8"))
    return [match.group(2) for match in found if match.group(1) == language]


def headings(page: Path) -> list[str]:
    """Each heading of ``page``, as text: its Markdown left out (code, links, emphasis)."""
    text = ANY_FENCE.sub("", page.read_text("utf-8"))
    found: list[str] = []
    for match in HEADING.finditer(text):
        plain = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", cast("str", match.group(1)))
        found.append(re.sub(r"[`*]|(?<!\w)_|_(?!\w)", "", plain))
    return found


def _numbered(ids: list[str], joiner: str) -> set[str]:
    """``ids``, each one after the first of the same made unique: ``-1`` or ``_1`` after it."""
    seen: Counter[str] = Counter()
    unique: set[str] = set()
    for one in ids:
        unique.add(one if seen[one] == 0 else f"{one}{joiner}{seen[one]}")
        seen[one] += 1
    return unique


def github_ids(page: Path) -> set[str]:
    """The ids GitHub gives the headings of ``page``: lowercase, spaces as ``-``, no punctuation."""
    ids = [re.sub(r"[^\w\- ]", "", heading.lower()).replace(" ", "-") for heading in headings(page)]
    return _numbered(ids, "-")


def site_ids(page: Path) -> set[str]:
    """The ids the docs site gives them: Python-Markdown's ``toc``, as ``scripts/docs`` builds."""
    return _numbered([slugify(heading, "-") for heading in headings(page)], "_")


def anchor_problems(page: Path) -> list[str]:
    """Each link of ``page`` to a heading that is not there, by either name."""
    found: list[str] = []
    for match in ANCHOR.finditer(page.read_text("utf-8")):
        path, anchor = cast("tuple[str, str]", match.groups())
        target = (page.parent / path).resolve() if path != "" else page
        if target.is_dir():
            target /= "README.md"
        if target.suffix != ".md" or not target.is_file():
            continue  # a file, or a folder with no page: the links test says whether it is there
        if anchor not in github_ids(target) or anchor not in site_ids(target):
            found.append(f"{path}#{anchor}: no such heading")
    return found


def commands(page: Path) -> list[list[str]]:
    """Each ``waldiez`` command of the page's ``sh`` blocks, as words (continued lines joined)."""
    found: list[list[str]] = []
    for block in blocks(page, "sh"):
        for line in block.replace("\\\n", " ").splitlines():
            words = shlex.split(line, comments=True)
            if words[:2] == ["uv", "run"]:
                words = words[2:]
            # After the image's name, what it runs.
            if words[:2] == ["docker", "run"] and "waldiez" in words:
                words = words[words.index("waldiez") + 1 :]
            if words[:1] == ["waldiez"]:
                found.append(words[1:])
    return found


def test_every_page_has_something_checked() -> None:
    assert [p.name for p in PAGES if commands(p) == [] and blocks(p, "json") == []] == ["index.md"]


def test_every_image_a_page_shows_is_there_and_every_one_there_is_shown() -> None:
    shown = {
        cast("str", match.group(1))
        for page in PAGES
        for match in IMAGE.finditer(page.read_text("utf-8"))
    }
    # A light screenshot is shown with its dark twin (docs/screenshots.py makes both).
    twins = {path.replace("-light.", "-dark.") for path in shown if "-light." in path}
    assets = ROOT / "docs" / "assets"
    there = {
        path.relative_to(ROOT / "docs").as_posix() for path in assets.rglob("*") if path.is_file()
    }
    assert shown | twins == there


@pytest.mark.parametrize("page", PAGES, ids=[p.stem for p in PAGES])
def test_a_page_s_whole_flows_load(page: Path) -> None:
    for block in blocks(page, "json"):
        if '"schema"' in block:
            doc = cast("JsonObject", json.loads(block))
            assert load(doc).warnings == [], page.name


def command_problems(page: Path) -> list[str]:
    """What in the page's ``waldiez`` commands the CLI or the repository does not have."""
    cli = typer.main.get_command(app)
    assert isinstance(cli, TyperGroup)
    problems: list[str] = []
    for name, *rest in commands(page):
        command = cli.commands.get(name)
        if command is None:
            problems.append(f"waldiez {name}: no such command")
            continue
        options = {opt for param in command.params for opt in param.opts}
        for word in rest:
            if word.startswith("-") and word.split("=")[0] not in options:
                problems.append(f"waldiez {name}: no option {word}")
            elif word.endswith(".waldiez") and not (word in MADE or (ROOT / word).is_file()):
                problems.append(f"waldiez {name}: no file {word}")
    return problems


@pytest.mark.parametrize(
    "page",
    [FRONT[0], *PAGES, *READMES],
    ids=["README", *(p.stem for p in PAGES), *(p.parent.name for p in READMES)],
)
def test_a_page_s_commands_are_the_cli_s(page: Path) -> None:
    assert command_problems(page) == []


@pytest.mark.parametrize("page", FRONT, ids=[p.stem for p in FRONT])
def test_the_front_pages_links_lead_somewhere(page: Path) -> None:
    links = [cast("str", match.group(1)) for match in LINK.finditer(page.read_text("utf-8"))]
    assert links != []
    assert [link for link in links if not (ROOT / link).exists()] == []


@pytest.mark.parametrize("page", ANCHORED, ids=[str(p.relative_to(ROOT)) for p in ANCHORED])
def test_a_link_to_a_heading_finds_it(page: Path) -> None:
    assert anchor_problems(page) == []


def test_a_heading_is_named_as_github_and_the_site_name_it(tmp_path: Path) -> None:
    page = tmp_path / "page.md"
    _ = page.write_text(
        "# Title\n\n## On `waldiez edit`: [a link](x.md) and *more*\n\n## Again\n\n"
        "## Again\n\n```sh\n# not a heading\n```\n\n## A — b\n",
        "utf-8",
    )
    assert github_ids(page) == {
        "title",
        "on-waldiez-edit-a-link-and-more",
        "again",
        "again-1",
        "a--b",
    }
    assert site_ids(page) == {"title", "on-waldiez-edit-a-link-and-more", "again", "again_1", "a-b"}


def test_a_link_to_a_heading_that_is_not_there_is_said(tmp_path: Path) -> None:
    (tmp_path / "folder").mkdir()
    _ = (tmp_path / "folder" / "README.md").write_text("# Folder\n\n## Run it\n", "utf-8")
    _ = (tmp_path / "tools.py").write_text("", "utf-8")
    page = tmp_path / "page.md"
    _ = page.write_text(
        "# Page\n\n## Here\n\n[ok](#here), [gone](#there), [in](folder/#run-it), "
        "[out](folder/README.md#build-it), [code](tools.py#L1), [none](nowhere.md#x)\n",
        "utf-8",
    )
    assert anchor_problems(page) == [
        "#there: no such heading",
        "folder/README.md#build-it: no such heading",
    ]


def test_a_command_that_drifted_is_said(tmp_path: Path) -> None:
    page = tmp_path / "page.md"
    text = """```sh
uv run waldiez run examples/none.waldiez --fast \\
    --llm fake  # a comment
waldiez launch
docker run --rm -v "$PWD:/flows" waldiez waldiez edit --slow
docker run --rm waldiez wactorz
make build
```
"""
    _ = page.write_text(text, "utf-8")
    assert command_problems(page) == [
        "waldiez run: no file examples/none.waldiez",
        "waldiez run: no option --fast",
        "waldiez launch: no such command",
        "waldiez edit: no option --slow",
    ]
