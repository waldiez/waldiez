# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: INP001 (a script run by hand, beside the images it makes; not a package)
"""The editor guide's screenshots: ``docs/assets/editor/<shot>-light.webp`` and ``-dark.webp``.

Run it by hand when the editor's look changes, from the repository's root, after ``make build``::

    uv run --with playwright --with pillow python docs/screenshots.py

(the first time, ``uv run --with playwright playwright install chromium`` too). It serves
``waldiez edit`` on a copy of ``examples/reflection``, on the fake model, and takes each shot
``docs/editor.md`` shows in a headless Chromium, once in each colour scheme. Nothing is saved
into ``examples``. It is not one of the checked scripts (``scripts/``): it needs a browser.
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
from typing import Literal

from PIL import Image
from playwright.async_api import Page, async_playwright

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "assets" / "editor"
WALDIEZ = ROOT / ".venv" / "bin" / "waldiez"
SIZE = {"width": 1280, "height": 800}
#: The fake model's replies, by what they answer (a part of the last message).
REPLIES = {
    "has not arrived": "Sorry to hear that. What is the order number?",
    "A-1042": "Thanks. A-1042 left the warehouse yesterday; it arrives tomorrow.",
}
Scheme = Literal["light", "dark"]
#: How long the editor is given for a step (ms).
STEP = 15_000


async def shoot(page: Page, name: str, scheme: Scheme) -> None:
    """The page as it is now, as ``<name>-<scheme>.webp``."""
    await page.wait_for_timeout(400)  # transitions and the canvas's fit settle
    png = await page.screenshot()
    with Image.open(io.BytesIO(png)) as image:
        image.save(OUT / f"{name}-{scheme}.webp", "WEBP", quality=85, method=6)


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
    # Two answers and two replies, then the run ends at its most turns.
    await library.get_by_role("button", name="chat", exact=True).click()
    await page.get_by_label("Most turns").fill("4")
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
    back = page.get_by_role("button", name="Back to editing")
    await page.wait_for_function(
        "() => [...document.querySelectorAll('button')].some("
        "b => b.textContent.trim() === 'Back to editing' && !b.disabled)",
        timeout=STEP,
    )
    await shoot(page, "done", scheme)

    await back.click()
    await library.get_by_text("Patterns", exact=True).click()
    await library.get_by_role("button", name="+ Reflection loop").click()
    await page.get_by_role("button", name="Fit View").click()
    await shoot(page, "pattern", scheme)


async def served(folder: Path, then: Callable[[str], Awaitable[None]]) -> None:
    """``waldiez edit`` on ``folder`` while ``then`` runs with its address; stopped after."""
    env = {**os.environ, "LLM_FAKE_SCRIPT": json.dumps(REPLIES)}
    process = await asyncio.create_subprocess_exec(
        WALDIEZ,
        *("edit", folder / "reflection.waldiez", "--no-browser", "--llm", "fake"),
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
    """Both colour schemes' shots, each on a fresh copy of the example."""
    OUT.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch()
        for scheme in ("light", "dark"):
            with tempfile.TemporaryDirectory(prefix="waldiez-shots-") as tmp:
                folder = Path(tmp) / "flows"
                _ = shutil.copytree(ROOT / "examples" / "reflection", folder)

                async def visit(address: str, scheme: Scheme = scheme) -> None:
                    page = await browser.new_page(viewport=SIZE, color_scheme=scheme)
                    _ = await page.goto(address)
                    await tour(page, scheme)
                    await page.close()

                await served(folder, visit)
        await browser.close()
    _ = sys.stdout.write(f"Wrote {len(list(OUT.glob('*.webp')))} images in {OUT}\n")


if __name__ == "__main__":
    asyncio.run(main())
