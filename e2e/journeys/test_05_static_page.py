# SPDX-License-Identifier: Apache-2.0
"""On the static page: a flow made from nothing; an example, then a file, edited and downloaded."""

import functools
import http.server
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest

import waldiez
from e2e.looking import Watched
from e2e.stack import FLOWS, ROOT

DIST = ROOT / "frontend" / "site" / "dist"


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *_: object) -> None:
        """Nothing: a journey's output is what went wrong in it."""


@pytest.fixture(name="site")
def served_site() -> Iterator[str]:
    """The built page, served as any web server would."""
    assert (DIST / "index.html").is_file(), "run: make build"
    handler = functools.partial(_Quiet, directory=str(DIST))
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        yield f"http://127.0.0.1:{server.server_port}/"
        server.shutdown()


async def test_a_flow_is_made_from_nothing(watched: Watched, site: str, tmp_path: Path) -> None:
    page = watched.page
    _ = await page.goto(site)
    await page.get_by_role("button", name="New flow").click()
    library = page.get_by_role("navigation", name="Library")
    await library.get_by_role("button", name="assistant", exact=True).click()
    await page.get_by_role("textbox", name="Prompt").fill("Answer in one sentence.")
    _ = await page.get_by_label("or an example").select_option(index=1)
    await page.get_by_text("changes not downloaded").wait_for()
    await watched.look("asked before losing a change")
    await page.get_by_role("button", name="Keep editing").click()
    async with page.expect_download() as started:
        await page.get_by_role("button", name="Download").click()
    kept = tmp_path / "made.waldiez"
    await (await started.value).save_as(kept)
    loaded = waldiez.load(kept)
    assert loaded.warnings == []
    assert (
        getattr(loaded.flow.participants["assistant"], "prompt", None) == "Answer in one sentence."
    )


async def test_a_flow_is_opened_changed_and_downloaded(
    watched: Watched, site: str, tmp_path: Path
) -> None:
    page = watched.page
    _ = await page.goto(site)
    await page.get_by_label("or an example").wait_for()
    await watched.look("nothing open")
    _ = await page.get_by_label("or an example").select_option(index=1)
    await page.get_by_role("navigation", name="Library").wait_for()
    await watched.look("an example")

    await page.locator("input[type=file]").first.set_input_files(FLOWS / "review.waldiez")
    library = page.get_by_role("navigation", name="Library")
    await library.get_by_role("button", name="critic", exact=True).click()
    await page.get_by_role("textbox", name="Prompt").fill("Review it, or reply APPROVED.")
    async with page.expect_download() as started:
        await page.get_by_role("button", name="Download").click()
    kept = tmp_path / "kept.waldiez"
    await (await started.value).save_as(kept)
    critic = waldiez.load(kept).flow.participants["critic"]
    assert getattr(critic, "prompt", None) == "Review it, or reply APPROVED."
