# SPDX-License-Identifier: Apache-2.0
"""Every conformance fixture runs through the routing core as the prototype ran it.

So it does with AG2 or LangGraph passing the turns, whose engines are of the same core.

The fixtures were recorded from a prototype of the routing, before this engine; any
engine must produce the same events, in the same order, and the same output,
and ask each turn the same: the prompt rendered on the same names, and the
same history.
"""

import random
from pathlib import Path

import pytest

import waldiez
from tests.conftest import CONFORMANCE, node, obj, read
from tests.scripted import from_fixture
from waldiez.engine import Engine, SpeakRequest
from waldiez.engine.ag2 import Ag2Engine
from waldiez.engine.langgraph import LangGraphEngine
from waldiez.flow.model import HumanParticipant, JsonObject, LlmParticipant
from waldiez.flow.templates import as_text, render


def _stem(path: Path) -> str:
    return path.stem


@pytest.mark.parametrize("kind", [Engine, Ag2Engine, LangGraphEngine])
@pytest.mark.parametrize("path", CONFORMANCE, ids=_stem)
async def test_fixture_runs_as_expected(path: Path, kind: type[Engine]) -> None:
    fixture = read(path)
    flow = waldiez.load(obj(fixture["flow"])).flow
    runtime = from_fixture(fixture)
    engine = kind(flow, runtime, runtime.listen, random.Random(0))  # noqa: S311 - seeded, for a repeatable run
    outcome = await engine.run(obj(fixture["input"]))
    events = [e.to_json() for e in runtime.events]
    for event in events:  # the prototype makes no model calls
        _ = event.pop("cost_usd", None)
        _ = event.pop("total_cost_usd", None)
    assert events == node(fixture, "expect.events")
    assert outcome.output == node(fixture, "expect.output")
    assert [asked(r) for r in runtime.requests] == node(fixture, "expect.asked")


def asked(request: SpeakRequest) -> JsonObject:
    """What a turn was asked, as a fixture records it."""
    part = request.participant
    prompt = part.prompt if isinstance(part, LlmParticipant | HumanParticipant) else None
    if isinstance(prompt, list):
        prompt = "\n".join(prompt)
    return {
        "conversation": request.conversation,
        "participant": request.participant_id,
        "prompt": None if prompt is None else as_text(render(prompt, request.names)),
        "history": [[e.kind, e.speaker, e.text] for e in request.history],
    }
