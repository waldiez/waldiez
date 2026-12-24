# SPDX-License-Identifier: Apache-2.0
"""On wactorz's dashboard: the waldiez tab, a run started, stepped and stopped there."""

from pathlib import Path

from e2e.looking import Watched
from e2e.stack import FLOWS, settings
from waldiez.launch import Launch, launched


async def test_a_run_is_started_stepped_and_stopped(watched: Watched, broker: int) -> None:
    page = watched.page
    watched.within = "wz-panel, .wz-panel, .waldiez"
    how = Launch(environ=settings(broker), llm="fake")
    async with launched(FLOWS / "review.waldiez", how) as running:
        _ = await page.goto(f"{running.url}/#/waldiez/{running.agent}")
        await page.get_by_role("textbox", name="Input").first.fill("hi")
        await page.get_by_role("button", name="Run", exact=True).first.click()
        ended = page.locator(".wz-ended")
        await ended.filter(has_text="approved").first.wait_for()

        await page.get_by_role("button", name="Step through").click()
        panel = page.get_by_role("region", name="Stepping")
        await panel.get_by_role("status").filter(has_text="Next: review starts").wait_for()
        await panel.get_by_role("button", name="Step", exact=True).click()
        await panel.get_by_role("status").filter(has_text="writer takes turn 1").wait_for()
        await watched.look("paused")

        await page.get_by_role("button", name="Editor", exact=True).click()
        await page.get_by_role("button", name=running.agent, exact=True).click()
        await panel.get_by_role("status").filter(has_text="writer takes turn 1").wait_for()
        await page.get_by_role("button", name="Stop run").click()
        await ended.filter(has_text="stopped").first.wait_for()
        await page.close()  # before its server goes, which it would go on asking


def test_the_tab_is_built() -> None:
    assert (Path(FLOWS).parents[1] / "waldiez" / "ext" / "panel.js").is_file(), "run: make build"
