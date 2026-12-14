# SPDX-License-Identifier: Apache-2.0
"""In ``waldiez edit``: a flow made, put right, saved, run, answered and stepped."""

import json
import re
from pathlib import Path

import waldiez
from e2e.looking import Watched
from e2e.stack import FLOWS, copies, editing, settings


async def test_a_first_flow_from_nothing_to_a_run(watched: Watched, tmp_path: Path) -> None:
    page = watched.page
    async with editing(tmp_path, tmp_path, settings()) as address:
        _ = await page.goto(address)
        await page.get_by_placeholder("New flow's name").wait_for()
        await page.get_by_role("button", name="Ask a specialist").wait_for()
        await watched.look("an empty folder")

        await page.get_by_placeholder("New flow's name").fill("support desk")
        await page.get_by_role("button", name="New", exact=True).click()
        library = page.get_by_role("navigation", name="Library")
        await library.get_by_role("button", name="assistant", exact=True).click()
        prompt = page.get_by_role("textbox", name="Prompt")
        await prompt.fill("Help with {last.txt}")
        await page.get_by_text("1 error").wait_for()
        toolbar = page.get_by_role("toolbar")
        assert await toolbar.get_by_role("button", name="Run").is_disabled()
        await watched.look("a problem")

        await prompt.fill("You help customers with their orders.")
        await page.keyboard.press("Control+s")
        saved = tmp_path / "support-desk.waldiez"
        await page.get_by_text("Changes not saved").wait_for(state="detached")
        assert waldiez.load(saved).flow.name == "support desk"

        await toolbar.get_by_role("button", name="Run").click()
        await watched.look("before a run")
        await page.get_by_role("button", name="Start").click()
        answer = page.get_by_role("textbox", name=re.compile("^Your answer"))
        await answer.fill("My order has not arrived.")
        await page.get_by_role("button", name="Answer").click()
        await page.get_by_text("What is the order number?").first.wait_for()
        await answer.wait_for()
        await watched.look("a person asked")
        await answer.fill("bye")
        await answer.press("Enter")
        await page.get_by_role("button", name="Run again").wait_for()
        await watched.look("a run over")
        await page.get_by_role("button", name="Back to editing").click()
        await library.wait_for()


async def test_a_flow_is_stepped_by_keyboard(watched: Watched, tmp_path: Path) -> None:
    page = watched.page
    (flow,) = copies(FLOWS / "review.waldiez", into=tmp_path)
    async with editing(flow, tmp_path, settings()) as address:
        _ = await page.goto(address)
        await page.get_by_role("toolbar").get_by_role("button", name="Run").click()
        await page.get_by_label("Input", exact=True).first.fill("hi")
        await page.get_by_role("button", name="Step through").click()
        panel = page.get_by_role("region", name="Stepping")
        status = panel.get_by_role("status")
        await panel.get_by_role("button", name="Step", exact=True).focus()
        for held in ("review starts", "writer takes turn 1", "critic takes turn 2"):
            await status.filter(has_text=f"Paused. Next: {held}").wait_for()
            if held.startswith("critic"):
                await watched.look("paused")
            await page.keyboard.press("Enter")
        await panel.get_by_role("button", name="Go on").click()
        await page.locator(".wz-ended", has_text="approved").first.wait_for()


async def test_a_pattern_is_placed_undone_and_kept(watched: Watched, tmp_path: Path) -> None:
    page = watched.page
    (flow,) = copies(FLOWS / "review.waldiez", into=tmp_path)
    before = json.loads(flow.read_text("utf-8"))
    async with editing(flow, tmp_path, settings()) as address:
        _ = await page.goto(address)
        library = page.get_by_role("navigation", name="Library")
        await library.get_by_text("Patterns", exact=True).click()
        await library.get_by_role("button", name="+ Handoffs").click()
        await watched.look("a pattern placed")
        await page.get_by_role("toolbar").get_by_role("button", name="Undo").click()
        await page.get_by_role("toolbar").get_by_role("button", name="Redo").click()
        await page.get_by_role("button", name="Save", exact=True).click()
        await page.get_by_text("Changes not saved").wait_for(state="detached")
    after = waldiez.load(flow).flow
    assert len(after.conversations) == len(before["conversations"]) + 1
