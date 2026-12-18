# SPDX-License-Identifier: Apache-2.0
"""No two names in a folder that macOS's or Windows' file systems, which ignore case, take as one.

A module's extension does not tell them apart either: the frontend's build resolves
``./Routing`` by trying ``.ts`` before ``.tsx``, so ``routing.ts`` beside ``Routing.tsx``
is the component's import there.
"""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
#: Folders of the project's own files.
OWN = ("waldiez", "scripts", "tests", "frontend", "docs", "examples", "e2e")
#: What is built, installed or exported into them, which git ignores.
LEFT_OUT = frozenset({"node_modules", "dist", "build", "coverage", "__pycache__", "exported"})
#: Extensions an import leaves out.
IMPORTED = (".tsx", ".ts", ".jsx", ".js", ".mjs")


def _as_one(name: str) -> str:
    """``name`` as a file system that ignores case, and an import, see it."""
    lowered = name.lower()
    for extension in IMPORTED:
        if lowered.endswith(extension):
            return lowered.removesuffix(extension)
    return lowered


def test_no_two_names_in_a_folder_differ_only_by_case() -> None:
    clashes: list[list[str]] = []
    for top in OWN:
        for folder, folders, files in os.walk(ROOT / top):
            folders[:] = [name for name in folders if name not in LEFT_OUT]
            seen: dict[str, list[str]] = {}
            for name in folders + files:
                seen.setdefault(_as_one(name), []).append(name)
            where = Path(folder).relative_to(ROOT).as_posix()
            clashes += [
                [f"{where}/{name}" for name in same] for same in seen.values() if len(same) > 1
            ]
    assert clashes == []
