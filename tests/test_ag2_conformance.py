# SPDX-License-Identifier: Apache-2.0
"""The conformance fixtures on the AG2 engine: the same route, ends and output as natively.

What each turn is shown is AG2's own (decisions.md → The AG2 engine), so a
fixture's ``asked`` is held only for what is ours in it: the prompt an `llm`
participant's turn is given, rendered on the same names. A fixture scripts a
turn, not its calls: a structured reply that does not match is asked again on
AG2, as natively, with the same prompt, and the asking that follows a model's
JSON Schema (``REPLY_AS_JSON``) is the runtime's, not the participant's prompt.
"""

from pathlib import Path
from typing import TYPE_CHECKING, cast

import pytest

import waldiez
from tests.ag2_scripted import CALL_COST, Scripted, fixture_lines, scripted
from tests.conftest import CONFORMANCE, node, obj, read
from waldiez.engine.ag2 import unsupported
from waldiez.engine.native.runtime import REPLY_AGAIN, REPLY_AS_JSON
from waldiez.flow.model import JsonObject

if TYPE_CHECKING:
    from pydantic import JsonValue

#: The fixtures this stage of the engine runs: what it refuses is listed by `unsupported`.
RUNS = [p for p in CONFORMANCE if unsupported(waldiez.load(obj(read(p)["flow"])).flow) == []]


def _list(value: object) -> list[JsonObject]:
    assert isinstance(value, list)
    return [obj(item) for item in cast("list[JsonValue]", value)]


def expected_events(fixture: JsonObject, people: set[str]) -> list[JsonObject]:
    """The fixture's events, a person's turns as both engines take them: the answer stripped.

    A fixture scripts the turn itself; a person's turn, on either engine, is
    what they typed with the whitespace around it left out.
    """
    events = [dict(e) for e in _list(node(fixture, "expect.events"))]
    for event in events:
        if event["event"] == "turn" and event["speaker"] in people:
            event["text"] = str(event["text"]).strip()
    return events


def _stem(path: Path) -> str:
    return path.stem


def test_this_stage_runs_some_of_them() -> None:
    assert [p.stem for p in RUNS] == [
        "chat-until-a-stop-word",
        "group-chat-round-robin",
        "handoffs-swarm-like",
        "reflection-loop",
    ]


@pytest.mark.parametrize("path", RUNS, ids=_stem)
async def test_fixture_takes_the_same_route_on_ag2(path: Path) -> None:
    fixture = read(path)
    run = scripted(obj(fixture["flow"]), fixture_lines(fixture))
    outcome = await run.engine().run(obj(fixture["input"]))
    assert run.said() == expected_events(fixture, set(run.people.lines))
    assert outcome.output == node(fixture, "expect.output")
    calls = sum(len(s.prompts) for s in run.llms.values())
    spent = [e.to_json().get("cost_usd", 0.0) for e in run.events]
    assert sum(float(str(c)) for c in spent) == CALL_COST * calls  # every call, on its turn
    asked = _list(node(fixture, "expect.asked"))
    prompts = {
        pid: [str(a["prompt"]) for a in asked if a["participant"] == pid] for pid in run.llms
    }
    assert {pid: turns(s) for pid, s in run.llms.items()} == prompts


def turns(model: Scripted) -> list[str]:
    """The participant's prompt at each of its turns: not again for a reply asked again."""
    again = REPLY_AGAIN.split("{}", 1)[0]
    return [
        prompt.split(f"\n\n{REPLY_AS_JSON}", 1)[0]
        for prompt, messages in zip(model.prompts, model.calls, strict=True)
        if not str(messages[-1]["content"]).startswith(again)
    ]
