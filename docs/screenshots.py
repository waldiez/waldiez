# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: INP001 (a script run by hand, beside the images it makes; not a package)
"""The docs' screenshots, each as ``<name>-light.webp`` and ``<name>-dark.webp``.

The editor guide's (``docs/assets/editor``) and each example's flow on the canvas
(``examples/<example>/canvas-*.webp``, which its README shows).

Run it by hand when the editor's look changes, from the repository's root, after ``make build``::

    uv run --with playwright --with pillow python docs/screenshots.py

(named examples alone: ``python docs/screenshots.py currency-chart``;
the first time, ``uv run --with playwright playwright install chromium`` too). It serves
``waldiez edit`` on a copy of each example, on the fake model, and takes each shot in a
headless Chromium, once in each colour scheme. Nothing is saved into ``examples`` but the
pictures. It is not one of the checked scripts (``scripts/``): it needs a browser.
"""

import asyncio
import io
import json
import os
import re
import shutil
import sys
import tempfile
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Literal, cast

from PIL import Image
from playwright.async_api import Page, async_playwright

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "assets" / "editor"
WALDIEZ = ROOT / ".venv" / "bin" / "waldiez"
SIZE = {"width": 1280, "height": 800}
#: An example's window: its canvas, between the side panels, is what is kept.
WIDE = {"width": 1680, "height": 900}
#: The fake model's replies, by what they answer (a part of the last message).
REPLIES = {
    "has not arrived": "Sorry to hear that. What is the order number?",
    "A-1042": "Thanks. A-1042 left the warehouse yesterday; it arrives tomorrow.",
}
Scheme = Literal["light", "dark"]
#: How long the editor is given for a step (ms).
STEP = 15_000


async def shoot(page: Page, name: str, scheme: Scheme, into: Path = OUT) -> None:
    """The page as it is now, as ``<name>-<scheme>.webp`` in ``into``."""
    await page.wait_for_timeout(400)  # transitions and the canvas's fit settle
    png = await page.screenshot()
    save(png, into / f"{name}-{scheme}.webp")


def save(png: bytes, path: Path) -> None:
    """A screenshot as webp: a third of the png's size, and as sharp."""
    with Image.open(io.BytesIO(png)) as image:
        image.save(path, "WEBP", quality=85, method=6)


#: What a flow's picture keeps around it (px).
MARGIN = 24
#: The canvas's nodes and edges, each as [left, top, right, bottom] on the page.
DRAWN = """els => els.map(e => {
    const r = e.getBoundingClientRect();
    return [r.left, r.top, r.right, r.bottom];
})"""


async def canvas(page: Page, example: str, scheme: Scheme) -> None:
    """The example's flow on the canvas, as its folder's ``canvas-<scheme>.webp``.

    Fitted to the canvas, then cut to what is drawn, with a margin.
    """
    drawn = ".react-flow__viewport :is(.react-flow__node, .react-flow__edge-path)"
    nodes = page.locator(drawn)  # not the edges' legend, outside the viewport
    await page.locator(".react-flow__viewport .react-flow__node").first.wait_for(timeout=STEP)
    await page.get_by_role("button", name="Fit View").click()
    # The buttons sit in a corner that a tall flow's picture takes in.
    _ = await page.locator(".react-flow__controls").evaluate("e => { e.style.display = 'none'; }")
    await page.wait_for_timeout(600)
    boxes = cast("list[list[float]]", await nodes.evaluate_all(DRAWN))
    left = min(box[0] for box in boxes) - MARGIN
    top = min(box[1] for box in boxes) - MARGIN
    right = max(box[2] for box in boxes) + MARGIN
    bottom = max(box[3] for box in boxes) + MARGIN
    clip = {"x": left, "y": top, "width": right - left, "height": bottom - top}
    png = await page.screenshot(clip=clip)  # pyright: ignore[reportArgumentType]
    save(png, ROOT / "examples" / example / f"canvas-{scheme}.webp")


async def tour(page: Page, scheme: Scheme) -> None:
    """Each shot, in the order ``docs/editor.md`` tells them."""
    library = page.get_by_role("navigation", name="Library")
    await library.get_by_role("button", name="writer", exact=True).wait_for(timeout=STEP)
    await shoot(page, "open", scheme)

    await page.get_by_placeholder("New flow's name").fill("support desk")
    await page.get_by_role("button", name="New", exact=True).click()
    assistant = library.get_by_role("button", name="assistant", exact=True)
    await assistant.wait_for(timeout=STEP)
    await shoot(page, "new", scheme)

    await assistant.click()
    prompt = page.get_by_role("textbox", name="Prompt")
    await prompt.click()
    await prompt.press("End")
    await prompt.press_sequentially(" Reply to {")
    await shoot(page, "complete", scheme)

    await prompt.press_sequentially("last.txt}")
    await page.keyboard.press("Escape")
    await page.get_by_text("1 error").wait_for(timeout=STEP)
    await shoot(page, "problem", scheme)

    await prompt.fill("You help customers with their orders.")
    await runs(page, scheme)

    await page.get_by_role("button", name="Back to editing").click()
    await library.get_by_text("Patterns", exact=True).click()
    await library.get_by_role("button", name="+ Reflection loop").click()
    await page.get_by_role("button", name="Fit View").click()
    await shoot(page, "pattern", scheme)


async def runs(page: Page, scheme: Scheme) -> None:
    """The flow run to its end, then stepped, and stopped while it is paused."""
    await page.get_by_role("button", name="Run", exact=True).click()
    await page.get_by_placeholder("text, a JSON object, or nothing").fill("")
    await page.get_by_role("button", name="Start").click()
    answer = page.get_by_role("textbox", name=re.compile("^Your answer"))
    await answer.fill("My order has not arrived.")
    await page.get_by_role("button", name="Answer").click()
    await page.get_by_text(REPLIES["has not arrived"]).first.wait_for(timeout=STEP)
    await answer.wait_for(timeout=STEP)
    await shoot(page, "run", scheme)

    await answer.fill("A-1042")
    await page.get_by_role("button", name="Answer").click()
    await page.get_by_text(REPLIES["A-1042"]).first.wait_for(timeout=STEP)
    await answer.fill("bye")
    await page.get_by_role("button", name="Answer").click()
    through = page.get_by_role("button", name="Step through")
    await through.wait_for(timeout=STEP)  # shown again once the run is over
    await shoot(page, "done", scheme)

    await through.click()
    stepping = page.get_by_role("region", name="Stepping")
    step = stepping.get_by_role("button", name="Step", exact=True)
    for held in ("chat starts", "you takes turn 1"):
        await stepping.get_by_text(held).first.wait_for(timeout=STEP)
        await step.click()
    await answer.fill("My order has not arrived.")
    await page.get_by_role("button", name="Answer").click()
    await stepping.get_by_text("assistant takes turn 2").first.wait_for(timeout=STEP)
    await shoot(page, "step", scheme)
    await page.get_by_role("button", name="Stop run").click()
    await through.wait_for(timeout=STEP)


async def served(flow: Path, then: Callable[[str], Awaitable[None]]) -> None:
    """``waldiez edit`` on ``flow`` while ``then`` runs with its address; stopped after."""
    env = {**os.environ, "LLM_FAKE_SCRIPT": json.dumps(REPLIES)}
    process = await asyncio.create_subprocess_exec(
        WALDIEZ,
        *("edit", flow, "--no-browser", "--llm", "fake"),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        env=env,
    )
    try:
        assert process.stdout is not None  # noqa: S101 (piped just above)
        while True:
            line = await process.stdout.readline()
            if line == b"":
                message = "waldiez edit stopped before it said its address"
                raise SystemExit(message)
            if (found := re.search(rb"https?://\S+token=\S+", line)) is not None:
                break
        await then(found.group(0).decode())
    finally:
        process.terminate()
        _ = await process.wait()


async def main() -> None:
    """Both colour schemes' shots, each on a fresh copy of the example it shows."""
    OUT.mkdir(parents=True, exist_ok=True)
    examples = sorted(path.parent.name for path in (ROOT / "examples").glob("*/*.waldiez"))
    asked = sys.argv[1:] or ["", *examples]  # "": the editor guide's tour
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch()
        for scheme in ("light", "dark"):
            for example in asked:
                with tempfile.TemporaryDirectory(prefix="waldiez-shots-") as tmp:
                    name = example or "reflection"
                    folder = shutil.copytree(ROOT / "examples" / name, Path(tmp) / name)

                    async def visit(
                        address: str, scheme: Scheme = scheme, example: str = example
                    ) -> None:
                        size = WIDE if example != "" else SIZE
                        page = await browser.new_page(
                            viewport=size,
                            color_scheme=scheme,
                            device_scale_factor=1 if example == "" else 2,  # small print, sharp
                        )
                        _ = await page.goto(address)
                        if example == "":
                            await tour(page, scheme)
                        else:
                            await canvas(page, example, scheme)
                        await page.close()

                    await served(folder / f"{name}.waldiez", visit)
        await browser.close()
    _ = sys.stdout.write(f"Wrote {2 * (len(examples) + 8)} images\n")


if __name__ == "__main__":
    asyncio.run(main())
