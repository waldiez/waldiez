# SPDX-License-Identifier: Apache-2.0
"""The conformance fixtures on the code a flow is exported as: the route the engines take.

The code is not the engine's, so this is what holds the two to the same flow:
who speaks in what order, each conversation's end and context, and the output.
"""

from pathlib import Path
from typing import TYPE_CHECKING, cast

import pytest

from tests.ag2_scripted import fixture_lines, fixture_picks, scripted
from tests.conftest import CONFORMANCE, node, obj, read
from tests.flow_code import CODE, Code
from tests.test_ag2_conformance import expected_events, turns

if TYPE_CHECKING:
    from waldiez.engine.engines import EngineName


@pytest.fixture(name="code", params=CODE)
def _code(request: pytest.FixtureRequest) -> Code:
    """The code of each framework."""
    return Code(cast("EngineName", request.param))


def _stem(path: Path) -> str:
    return path.stem


@pytest.mark.parametrize("path", CONFORMANCE, ids=_stem)
async def test_fixture_takes_the_same_route_in_code(code: Code, path: Path, tmp_path: Path) -> None:
    fixture = read(path)
    run = scripted(obj(fixture["flow"]), fixture_lines(fixture), fixture_picks(fixture))
    events = await code.run(run, tmp_path / "out", obj(fixture["input"]))
    expected = expected_events(fixture, set(run.people.lines))
    assert events == [e for e in expected if e["event"] != "speaking"]
    assert events[-1]["output"] == node(fixture, "expect.output")
    asked = node(fixture, "expect.asked")
    assert isinstance(asked, list)
    prompts = {
        pid: [str(obj(a)["prompt"]) for a in asked if obj(a)["participant"] == pid]
        for pid in run.llms
    }
    assert {pid: turns(s) for pid, s in run.llms.items()} == prompts
