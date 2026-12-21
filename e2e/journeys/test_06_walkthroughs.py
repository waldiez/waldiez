# SPDX-License-Identifier: Apache-2.0
"""Each example's walkthrough, done in ``waldiez edit``: it builds the example's flow.

The steps are its README's "Build it in the editor", done as the reader is told
(``e2e/walkthroughs.py``); what is saved is held to the example's flow, but for
where the editor drew it. A step the editor no longer takes, or that builds
another flow, fails here, not in a reader's hands.
"""

from pathlib import Path

import pytest

from e2e.looking import Watched
from e2e.stack import editing, settings
from e2e.walkthroughs import (
    EXAMPLES,
    as_compared,
    build,
    built_flow,
    differences,
    start_with,
    walkthroughs,
)


@pytest.mark.parametrize("example", walkthroughs())
async def test_a_walkthrough_builds_its_example(
    watched: Watched, tmp_path: Path, example: str
) -> None:
    folder = tmp_path / example
    folder.mkdir()
    start_with(example, folder)
    async with editing(folder, folder, settings()) as address:
        _ = await watched.page.goto(address)
        await build(watched.page, example)
    built = as_compared(built_flow(folder))
    assert list(differences(built, as_compared(EXAMPLES / example / f"{example}.waldiez"))) == []
