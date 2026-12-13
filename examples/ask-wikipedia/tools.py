# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: INP001 (a flow's own tools, loaded from its folder; not a package)
"""The assistant's tools: searching and reading https://www.wikipedia.org, with no key."""

import re
from typing import TypedDict

import aiohttp
from pydantic import BaseModel

URL = "https://{language}.wikipedia.org/w/api.php"
#: Wikipedia asks programs to say who they are: put your own name and contact here.
HEADERS = {"User-Agent": "flow-example/1.0"}
TIMEOUT = aiohttp.ClientTimeout(total=30)
#: How much of a page a model is given, in characters: of its introduction, and of its text.
INTRODUCTION, TEXT = 600, 12_000
#: A heading in a page's text: "== Name ==", with one more = on each side a level down.
HEADING = re.compile(r"^(={2,}) (.+?) \1$", re.MULTILINE)


class Found(TypedDict):
    """A page found: its title, its address and how it starts."""

    title: str
    url: str
    introduction: str


class Read(TypedDict):
    """The text of a page or a section, without tables; and its ``sections`` when it is ``cut``."""

    title: str
    url: str
    text: str
    cut: bool
    sections: list[str]


class _Page(BaseModel):
    title: str
    index: int = 0
    missing: bool = False
    fullurl: str = ""
    extract: str = ""


class _Query(BaseModel):
    pages: list[_Page] = []


class _Answer(BaseModel):
    """What is read of Wikipedia's answer; nothing found, it has no query."""

    query: _Query = _Query()


async def search_wikipedia(words: str, language: str = "en") -> list[Found]:
    """Search Wikipedia for a few words; the first pages' titles, addresses and how they start.

    `language` is the code of the Wikipedia to search, in whose language the words are.
    """
    pages = await _pages(
        language,
        generator="search",
        gsrsearch=words,
        gsrlimit="5",
        exintro="1",
        exlimit="5",
    )
    return [
        {"title": page.title, "url": page.fullurl, "introduction": page.extract[:INTRODUCTION]}
        for page in sorted(pages, key=lambda page: page.index)
    ]


async def read_page(title: str, language: str = "en", section: str = "") -> Read:
    """Read a page of Wikipedia, by the title a search gave and in the same language.

    A long page is cut, and its sections named: read one by giving its name as `section`.
    """
    page = next(iter(await _pages(language, titles=title, redirects="1")), None)
    if page is None or page.missing:
        message = f"there is no page {title!r} in the Wikipedia of {language!r}: search for it"
        raise ValueError(message)
    text = page.extract if section == "" else _section(page.extract, section)
    cut = len(text) > TEXT
    return {
        "title": page.title,
        "url": page.fullurl,
        "text": text[:TEXT],
        "cut": cut,
        "sections": [found[2] for found in HEADING.finditer(text)] if cut else [],
    }


def _section(text: str, name: str) -> str:
    """The section of a page with a name, and those within it."""
    headings = list(HEADING.finditer(text))
    wanted = next((h for h in headings if h[2].lower() == name.strip().lower()), None)
    if wanted is None:
        message = f"it has no section {name!r}, only: {', '.join(h[2] for h in headings)}"
        raise ValueError(message)
    after = (
        h.start() for h in headings if h.start() > wanted.start() and len(h[1]) <= len(wanted[1])
    )
    return text[wanted.start() : next(after, len(text))]


async def _pages(language: str, **asked: str) -> list[_Page]:
    """The pages asked for, each with its address and its text."""
    if not language.isalpha():  # it is part of the address
        message = f"{language!r} is not a language's code, like en or el"
        raise ValueError(message)
    always = {
        "action": "query",
        "format": "json",
        "formatversion": "2",
        "prop": "extracts|info",
        "explaintext": "1",
        "inprop": "url",
    }
    async with (
        aiohttp.ClientSession(timeout=TIMEOUT, headers=HEADERS, raise_for_status=True) as session,
        session.get(URL.format(language=language), params=always | asked) as response,
    ):
        return _Answer.model_validate_json(await response.read()).query.pages
