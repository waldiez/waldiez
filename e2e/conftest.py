# SPDX-License-Identifier: Apache-2.0
"""What the journeys share: the browser, a page watched in it, and a broker."""

from collections.abc import AsyncGenerator
from pathlib import Path

import pytest
from playwright.async_api import async_playwright

from e2e import stack
from e2e.looking import Watched


@pytest.fixture(name="watched")
async def watched_page(request: pytest.FixtureRequest) -> AsyncGenerator[Watched]:
    """A page in a browser of its own; what went wrong on it fails the journey."""
    module = Path(str(request.path)).stem.removeprefix("test_")
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch()
        context = await browser.new_context(viewport={"width": 1440, "height": 900})
        context.set_default_timeout(30_000)
        watched = Watched(await context.new_page(), module)
        yield watched
        await browser.close()
    assert watched.problems == []


@pytest.fixture(name="broker")
async def own_broker(tmp_path: Path) -> AsyncGenerator[int]:
    """The port of a broker started for this journey."""
    folder = tmp_path / "broker"
    folder.mkdir()
    async with stack.broker(folder) as port:
        yield port
