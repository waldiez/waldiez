# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: INP001 (a flow's own tools, loaded from its folder; not a package)
"""The research ideas' tool: a search of arXiv's papers, which takes no key.

It asks DataCite (https://datacite.org), where arXiv registers every paper: arXiv's own
search turns many requests away when it is busy.
"""

import re
from typing import Literal, TypedDict

import aiohttp
from pydantic import BaseModel

URL = "https://api.datacite.org/dois"
TIMEOUT = aiohttp.ClientTimeout(total=30)


class Paper(TypedDict):
    """A paper, as the models read it."""

    title: str
    published: str
    link: str
    abstract: str


class _Title(BaseModel):
    title: str


class _Date(BaseModel):
    date: str
    dateType: str  # noqa: N815  # DataCite's name


class _Description(BaseModel):
    description: str
    descriptionType: str  # noqa: N815  # DataCite's name


class _Attributes(BaseModel):
    url: str
    titles: list[_Title]
    dates: list[_Date]
    descriptions: list[_Description]


class _Record(BaseModel):
    attributes: _Attributes


class _Answer(BaseModel):
    """What is read of DataCite's answer."""

    data: list[_Record]


class NoAnswerError(TimeoutError):
    """The search did not answer in time."""

    def __init__(self) -> None:
        """Say that it may work later."""
        super().__init__(
            "the search of arXiv's papers is not answering: try again in a few minutes"
        )


async def search_papers(
    words: str, sort: Literal["newest", "relevance"] = "relevance", max_results: int = 5
) -> list[Paper]:
    """Search arXiv for the papers whose title and abstract have all of two or three words."""
    asked = {
        "query": " AND ".join(_about(word) for word in re.findall(r"\w+", words.lower())),
        "client-id": "arxiv.content",
        "sort": "-created" if sort == "newest" else "relevance",
        "page[size]": str(max_results),
    }
    try:
        async with (
            aiohttp.ClientSession(timeout=TIMEOUT, raise_for_status=True) as session,
            session.get(URL, params=asked) as response,
        ):
            answer = _Answer.model_validate_json(await response.read())
    except TimeoutError as error:
        raise NoAnswerError from error
    return [_paper(record.attributes) for record in answer.data]


def _about(word: str) -> str:
    """Ask for ``word`` in the title or abstract, or it with an s more or less: its plural."""
    either = f"({word} OR {word[:-1] if word.endswith('s') else word + 's'})"
    return f"(titles.title:{either} OR descriptions.description:{either})"


def _paper(found: _Attributes) -> Paper:
    """What a model needs of a record: the first version's date, and the abstract."""
    return {
        "title": found.titles[0].title,
        "published": min((d.date for d in found.dates if d.dateType == "Submitted"), default="")[
            :10
        ],
        "link": found.url,
        "abstract": next(
            (d.description for d in found.descriptions if d.descriptionType == "Abstract"), ""
        ),
    }
