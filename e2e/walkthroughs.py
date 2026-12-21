# SPDX-License-Identifier: Apache-2.0
"""The examples' walkthroughs, done in the editor: each flow built from nothing.

Each step of an example's ``walkthrough/steps.toml`` (``scripts/walkthroughs.py``)
is done as its README tells the reader, by the labels the editor shows. Then
the flow is saved and held to the example's: the same flow, but for where the
editor drew things (``ui``). A journey does that for every example
(``journeys/test_06_walkthroughs.py``); run by hand, it also takes each step's
pictures into the example's ``walkthrough/``, writing only those that changed::

    uv run --with pillow python -m e2e.walkthroughs [example ...]
"""

import asyncio
import io
import json
import shutil
import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import cast

from playwright.async_api import Locator, Page, ViewportSize, async_playwright

import waldiez
from scripts.walkthroughs import (
    EXAMPLES,
    FOLDER,
    Action,
    Add,
    Check,
    Expand,
    Fill,
    New,
    Pick,
    Press,
    Select,
    Shot,
    Walkthrough,
    picture,
)

from .stack import editing, settings

#: How far apart a pixel of a picture taken again may be (of 255, in any colour) and still be
#: the same: twice what drawing the same screen again was seen to make (20).
CHANGED = 40
#: The window the pictures are taken in, as the editor guide's are.
SIZE: ViewportSize = {"width": 1280, "height": 800}


def walkthroughs() -> list[str]:
    """The examples that have a walkthrough."""
    return sorted(path.parent.parent.name for path in EXAMPLES.glob(f"*/{FOLDER}/steps.toml"))


def steps_of(example: str) -> Walkthrough:
    """The example's steps."""
    return Walkthrough.read(EXAMPLES / example / FOLDER / "steps.toml")


def _inside(page: Page, within: tuple[str, ...]) -> Page | Locator:
    """The part of the page named last in ``within``, each inside the one before."""
    scope: Page | Locator = page
    for name in within:
        scope = (
            scope.get_by_role("group", name=name, exact=True)
            .or_(scope.get_by_role("region", name=name, exact=True))
            .or_(scope.get_by_role("navigation", name=name, exact=True))
            .or_(scope.get_by_role("complementary", name=name, exact=True))
            .first
        )
    return scope


async def act(page: Page, action: Action) -> None:
    """Do ``action`` as the reader is told to.

    Where a label is on more than one control in its part, the first is meant (a
    group's own ``Kind`` comes before a group's inside it); building the wrong
    flow fails at the end, where it is held to the example's.
    """
    match action:
        case New(name):
            await page.get_by_placeholder("New flow's name").fill(name)
            await page.get_by_role("button", name="New", exact=True).click()
            library = page.get_by_role("navigation", name="Library")
            await library.get_by_role("heading", name="Participants").wait_for()
        case Select(name):
            library = page.get_by_role("navigation", name="Library")
            await library.get_by_role("button", name=name, exact=True).click()
        case Press(button, within):
            await _inside(page, within).get_by_role("button", name=button, exact=True).first.click()
        case Fill(label, text, within):
            box = _inside(page, within).get_by_label(label, exact=True).first
            await box.fill(text)
            await box.blur()  # what is taken on leaving the box: a name's id, an id
        case Add(label, text, within):
            box = _inside(page, within).get_by_label(label, exact=True).first
            await box.fill(text)
            await box.press("Enter")
        case Pick(label, option, within):
            listed = _inside(page, within).get_by_label(label, exact=True).first
            # By what it reads, or, where that has more (a tool's kind), by its value: the id.
            if option in await listed.locator("option").all_inner_texts():
                _ = await listed.select_option(label=option)
            else:
                _ = await listed.select_option(value=option)
        case Check(label, within, ticked):
            box = _inside(page, within).get_by_label(label, exact=True).first
            await box.set_checked(ticked)
        case Expand(name):
            inspector = page.get_by_role("complementary", name="Inspector")
            await inspector.get_by_text(name, exact=True).first.click()


def part(page: Page, shot: Shot) -> Page | Locator:
    """What a picture shows: the page, or one of its parts."""
    match shot:
        case "page":
            return page
        case "library":
            return page.get_by_role("navigation", name="Library")
        case "canvas":
            return page.get_by_role("application")
        case "inspector":
            return page.get_by_role("complementary", name="Inspector")


async def shoot(page: Page, shot: Shot, path: Path) -> None:
    """The page, or the part ``shot`` names, as a webp at ``path``, when it shows something new."""
    await page.wait_for_timeout(400)  # transitions and the canvas's fit settle
    keep(await part(page, shot).screenshot(), path)


def keep(png: bytes, path: Path) -> None:
    """``png`` as a webp at ``path``: unless the picture there already shows the same.

    The same screen is not drawn to the same pixels twice (the canvas lands a fraction
    of a pixel apart, and its edges are shaded a little differently), so a picture is
    rewritten only when one of its pixels is `CHANGED` apart from the one there, or its
    size is not that one's: a commit then holds only pictures that show something new.
    Pillow makes the webp: only taking pictures needs it, as ``docs/screenshots.py`` does.
    """
    from PIL import Image, ImageChops  # noqa: PLC0415 (only for pictures, which the journey takes none of)

    made = io.BytesIO()
    with Image.open(io.BytesIO(png)) as image:
        image.save(made, "WEBP", quality=85, method=6)
    if path.is_file():
        with Image.open(made) as new, Image.open(path) as old:
            apart = ImageChops.difference(new.convert("RGB"), old.convert("RGB"))
            if (
                new.size == old.size
                and apart.point(lambda v: 255 if v > CHANGED else 0).getbbox() is None
            ):
                return
    _ = path.write_bytes(made.getvalue())


def start_with(example: str, folder: Path) -> None:
    """The files ``example``'s walkthrough starts with, copied into ``folder`` as a reader does."""
    for name in steps_of(example).files:
        _ = shutil.copyfile(EXAMPLES / example / name, folder / name)


async def build(page: Page, example: str, *, pictures: bool = False) -> None:
    """Every step of ``example``'s walkthrough, then Save; each picture taken when asked."""
    into = EXAMPLES / example / FOLDER
    for number, step in enumerate(steps_of(example).steps, 1):
        for action in step.do:
            await act(page, action)
        if pictures and step.shot is not None:
            await shoot(page, step.shot, into.parent / picture(number))
    await page.get_by_role("button", name="Save", exact=True).click()
    await page.get_by_text("Changes not saved").wait_for(state="detached")


def differences(built: object, example: object, at: str = "") -> Iterator[str]:
    """Where ``built`` is not ``example``: a JSON pointer, and what each has there."""
    if isinstance(built, dict) and isinstance(example, dict):
        mine, theirs = cast("dict[str, object]", built), cast("dict[str, object]", example)
        for key in sorted(set(mine) | set(theirs)):
            where = f"{at}/{key}"
            if key not in mine:
                yield f"{where}: missing (the example has {json.dumps(theirs[key])})"
            elif key not in theirs:
                yield f"{where}: not in the example (built {json.dumps(mine[key])})"
            else:
                yield from differences(mine[key], theirs[key], where)
    elif isinstance(built, list) and isinstance(example, list):
        mine_items, their_items = cast("list[object]", built), cast("list[object]", example)
        if len(mine_items) != len(their_items):
            yield f"{at}: {len(mine_items)} items, the example {len(their_items)}"
        for n, (a, b) in enumerate(zip(mine_items, their_items, strict=False)):
            yield from differences(a, b, f"{at}/{n}")
    elif json.dumps(built) != json.dumps(example):
        yield f"{at}: {json.dumps(built)}, the example {json.dumps(example)}"


#: What a flow says that is not the flow: where the editor drew it, and the waldiez that wrote it.
NOT_COMPARED = frozenset({"ui", "version"})


def as_compared(path: Path) -> dict[str, object]:
    """The flow at ``path`` as it is held to another, but for `NOT_COMPARED`.

    Its defaults left out, whether written or not: a result said to be the last
    turn is the result a conversation has when none is said. A prompt in lines,
    which the editor leaves to the file, is the text they make, joined by line
    breaks as the engines join them.
    """
    flow = waldiez.load(path).flow
    written = cast(
        "dict[str, object]", flow.model_dump(mode="json", by_alias=True, exclude_defaults=True)
    )
    participants = cast("dict[str, dict[str, object]]", written.get("participants", {}))
    for participant in participants.values():
        prompt = participant.get("prompt")
        if isinstance(prompt, list):
            participant["prompt"] = "\n".join(cast("list[str]", prompt))
    return {key: value for key, value in written.items() if key not in NOT_COMPARED}


def built_flow(folder: Path) -> Path:
    """The one flow saved in ``folder``."""
    (saved,) = folder.glob("*.waldiez")
    return saved


async def main(asked: list[str]) -> None:
    """Each asked example (all, when none is) built, its pictures taken, in light."""
    examples = asked if asked != [] else walkthroughs()
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch()
        for example in examples:
            with tempfile.TemporaryDirectory(prefix="waldiez-walk-") as tmp:
                folder = Path(tmp) / example  # the editor shows the folder's name
                folder.mkdir()
                start_with(example, folder)
                async with editing(folder, folder, settings()) as address:
                    page = await browser.new_page(viewport=SIZE, color_scheme="light")
                    _ = await page.goto(address)
                    await build(page, example, pictures=True)
                    await page.close()
                found = list(
                    differences(
                        as_compared(built_flow(folder)),
                        as_compared(EXAMPLES / example / f"{example}.waldiez"),
                    )
                )
                if found != []:
                    message = f"{example}: not the example's flow:\n  " + "\n  ".join(found)
                    raise SystemExit(message)
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:]))
