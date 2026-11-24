# SPDX-License-Identifier: Apache-2.0
"""Every conformance fixture runs through the routing core as the prototype ran it.

The fixtures come from the routing prototype (`.local/revive/prototype`); any
engine must produce the same events, in the same order, and the same output.
"""

import random
from pathlib import Path

import pytest

import waldiez
from tests.conftest import CONFORMANCE, node, obj, read
from tests.scripted import from_fixture
from waldiez.engine import Engine


def _stem(path: Path) -> str:
    return path.stem


@pytest.mark.parametrize("path", CONFORMANCE, ids=_stem)
async def test_fixture_runs_as_expected(path: Path) -> None:
    fixture = read(path)
    flow = waldiez.load(obj(fixture["flow"])).flow
    runtime = from_fixture(fixture)
    engine = Engine(flow, runtime, runtime.listen, random.Random(0))  # noqa: S311 - seeded, for a repeatable run
    outcome = await engine.run(obj(fixture["input"]))
    events = [e.to_json() for e in runtime.events]
    for event in events:
        _ = event.pop("cost_usd", None)
    assert events == node(fixture, "expect.events")
    assert outcome.output == node(fixture, "expect.output")
