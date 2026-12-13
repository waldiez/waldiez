# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: INP001 (a flow's own tools, loaded from its folder; not a package)
"""The ReAct flow's tool: a web search with Tavily (https://tavily.com), by key."""

import os

import aiohttp
from pydantic import BaseModel

from waldiez.tools import needs

URL = "https://api.tavily.com/search"
KEY = "TAVILY_API_KEY"
TIMEOUT = aiohttp.ClientTimeout(total=30)


class Found(BaseModel):
    """One result of a search."""

    title: str
    url: str
    content: str


class _Answer(BaseModel):
    """What is read of Tavily's answer."""

    results: list[Found]


class NoKeyError(RuntimeError):
    """The search's key is not set."""

    def __init__(self) -> None:
        """Say which variable to set, and where its key comes from."""
        super().__init__(f"{KEY} is not set: get a key at https://tavily.com")


@needs(KEY)
async def web_search(query: str, max_results: int = 3) -> list[Found]:
    """Search the web; the top results' titles, links and what each says on the query."""
    key = os.environ.get(KEY, "")
    if key == "":
        raise NoKeyError
    asked = {"query": query, "max_results": max_results}
    headers = {"Authorization": f"Bearer {key}"}
    async with (
        aiohttp.ClientSession(timeout=TIMEOUT, raise_for_status=True) as session,
        session.post(URL, json=asked, headers=headers) as response,
    ):
        return _Answer.model_validate_json(await response.read()).results
