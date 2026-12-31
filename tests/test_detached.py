# SPDX-License-Identifier: Apache-2.0
"""The runs a flow agent has going that nothing waits on."""

import asyncio

from pydantic import JsonValue

from waldiez.agent.detached import DetachedRuns


async def test_a_run_is_among_those_going_until_it_ends() -> None:
    runs = DetachedRuns()
    release = asyncio.Event()

    async def run() -> JsonValue:
        return await release.wait()

    runs.start("a", run())
    runs.start("b", run())
    assert (len(runs), list(runs)) == (2, ["a", "b"])
    assert runs.stop("a")
    assert (runs.stopping("a"), runs.stopping("b"), runs.stop("c")) == (True, False, False)
    release.set()
    _ = await asyncio.wait([runs["a"], runs["b"]])
    assert (len(runs), runs.stopping("a")) == (0, False)
