# SPDX-License-Identifier: Apache-2.0
"""The examples' notebooks: each ``examples/<name>/<flow>.waldiez`` beside its ``<flow>.ipynb``.

Each notebook is `waldiez.ipynb.notebook_text` of its flow, so it is written,
never edited by hand. Run ``python -m scripts.notebooks`` after changing a flow
(it writes every one); ``--check`` writes nothing and exits 1 naming each
notebook missing or out of step, as a test does.
"""

import sys
from pathlib import Path

from waldiez.flow import load
from waldiez.ipynb import notebook_text

#: The examples, each in its own folder.
EXAMPLES = Path(__file__).parent.parent / "examples"


def wanted(root: Path) -> dict[Path, str]:
    """Each example notebook's path, and what it should hold."""
    return {
        flow.with_suffix(".ipynb"): notebook_text(load(flow).flow, flow.name)
        for flow in sorted(root.glob("*/*.waldiez"))
    }


def stale(root: Path) -> list[Path]:
    """The notebooks missing, or holding other than their flow's."""
    return [
        path
        for path, text in wanted(root).items()
        if not path.exists() or path.read_text("utf-8") != text
    ]


def main(args: list[str]) -> int:
    """Write the notebooks, or with ``--check`` only say which are stale; the exit code."""
    if args == ["--check"]:
        behind = stale(EXAMPLES)
        for path in behind:
            print(f"{path}: not current: run python -m scripts.notebooks")  # noqa: T201  # a script's output
        return 1 if behind != [] else 0
    for path, text in wanted(EXAMPLES).items():
        _ = path.write_text(text, "utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
