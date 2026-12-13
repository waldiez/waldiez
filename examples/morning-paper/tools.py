# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: INP001 (a flow's own tools, loaded from its folder; not a package)
"""The press agency: what https://www.wikipedia.org says of today, with no key.

Its front page keeps a story for days, so each is marked new or not: new since yesterday.
"""

import datetime as dt
import html
import re
from typing import NotRequired, TypedDict

import aiohttp
from pydantic import BaseModel, Field, ValidationError

URL = "https://en.wikipedia.org/api/rest_v1/feed/featured/{day:%Y/%m/%d}"
#: Wikipedia asks programs to say who they are: put your own name and contact here.
HEADERS = {"User-Agent": "flow-example/1.0"}
TIMEOUT = aiohttp.ClientTimeout(total=30)
#: A story starts with the day it was added, such as "<!--Dec 12-->".
ADDED = re.compile(r"<!--\s*(\w{3})\w* (\d{1,2})\s*-->")
TAG = re.compile(r"<!--.*?-->|<[^>]+>", re.DOTALL)


class Story(TypedDict):
    """A story, whether it is new since yesterday, and the pages behind it."""

    story: str
    new: bool
    background: list[str]
    link: str


class News(TypedDict):
    """The day's news; not ``ready`` when there is a ``problem``, or no story at all."""

    ready: bool
    day: str
    stories: list[Story]
    on_this_day: list[str]
    problem: NotRequired[str]


class _Desktop(BaseModel):
    page: str


class _Urls(BaseModel):
    desktop: _Desktop


class _Page(BaseModel):
    extract: str = ""
    content_urls: _Urls


class _Story(BaseModel):
    story: str
    links: list[_Page] = Field(min_length=1)


class _Event(BaseModel):
    year: int
    text: str


class _Feed(BaseModel):
    news: list[_Story] = []
    onthisday: list[_Event] = []


async def get_news() -> News:
    """Today's news, and what happened on this day in other years."""
    today = dt.datetime.now(dt.UTC).date()
    try:
        async with (
            aiohttp.ClientSession(
                timeout=TIMEOUT, headers=HEADERS, raise_for_status=True
            ) as session,
            session.get(URL.format(day=today)) as response,
        ):
            feed = _Feed.model_validate_json(await response.read())
    except (aiohttp.ClientError, TimeoutError) as error:
        return _none(today, f"Wikipedia did not answer ({type(error).__name__})")
    except ValidationError:
        return _none(today, "Wikipedia gave the news in a form not known here")
    if feed.news == []:
        return _none(today, "Wikipedia has no news today")
    return {
        "ready": True,
        "day": _day(today),
        "stories": [_story(story, today) for story in feed.news],
        "on_this_day": [f"{event.year}: {event.text}" for event in feed.onthisday],
    }


def _none(today: dt.date, problem: str) -> News:
    return {
        "ready": False,
        "day": _day(today),
        "stories": [],
        "on_this_day": [],
        "problem": problem,
    }


def _day(day: dt.date) -> str:
    return f"{day:%A} {day.day} {day:%B %Y}"


def _story(story: _Story, today: dt.date) -> Story:
    return {
        "story": " ".join(html.unescape(TAG.sub("", story.story)).split()),
        "new": _is_new(story.story, today),
        "background": [page.extract for page in story.links if page.extract != ""],
        "link": story.links[0].content_urls.desktop.page,
    }


def _is_new(story: str, today: dt.date) -> bool:
    """Whether it was added today or yesterday; one that does not say when is taken as new."""
    added = ADDED.search(story)
    recent = {f"{day:%b} {day.day}" for day in (today, today - dt.timedelta(days=1))}
    return added is None or f"{added[1]} {int(added[2])}" in recent
