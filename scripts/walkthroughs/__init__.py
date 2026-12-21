# SPDX-License-Identifier: Apache-2.0
"""The examples' walkthroughs: each example built step by step in the editor.

An example's ``walkthrough/steps.toml`` says each step (`steps`). Its README's
"Build it in the editor" section is written from them (`readme`), never by
hand: run ``python -m scripts.walkthroughs`` after changing them; ``--check``
writes nothing and exits 1 naming each README out of step, as a test does.
The driver, ``e2e/walkthroughs.py``, does the steps in the editor, takes the
pictures, and holds what it built to the example's flow.
"""

import sys
from pathlib import Path

from .readme import with_section
from .steps import (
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
    Step,
    StepsError,
    Walkthrough,
    picture,
)


def wanted(root: Path) -> dict[Path, str]:
    """Each README with a walkthrough, and what it should hold."""
    found: dict[Path, str] = {}
    for steps in sorted(root.glob(f"*/{FOLDER}/steps.toml")):
        readme = steps.parent.parent / "README.md"
        found[readme] = with_section(readme.read_text("utf-8"), Walkthrough.read(steps))
    return found


def stale(root: Path) -> list[Path]:
    """The READMEs whose section is not what their steps say."""
    return [path for path, text in wanted(root).items() if path.read_text("utf-8") != text]


def main(args: list[str]) -> int:
    """Write the READMEs' sections, or with ``--check`` only say which are stale; the exit code."""
    if args == ["--check"]:
        behind = stale(EXAMPLES)
        for path in behind:
            _ = sys.stdout.write(f"{path}: not current: run python -m scripts.walkthroughs\n")
        return 1 if behind != [] else 0
    for path, text in wanted(EXAMPLES).items():
        with path.open("w", encoding="utf-8", newline="\n") as out:
            _ = out.write(text)
    return 0


__all__ = [
    "EXAMPLES",
    "FOLDER",
    "Action",
    "Add",
    "Check",
    "Expand",
    "Fill",
    "New",
    "Pick",
    "Press",
    "Select",
    "Shot",
    "Step",
    "StepsError",
    "Walkthrough",
    "main",
    "picture",
    "stale",
    "wanted",
]
