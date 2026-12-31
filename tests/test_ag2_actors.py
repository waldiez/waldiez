# SPDX-License-Identifier: Apache-2.0
"""The AG2 engine's `agent` participants: another wactorz actor asked for its turn, or a pick.

Each flow is run on both engines with the same scripts and the same actors:
the events, results, output and what each actor was sent must be the same.
"""

import json
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from scripts.notebooks import EXAMPLES
from tests.ag2_scripted import Line, scripted
from tests.conftest import put, read
from tests.test_ag2 import doc
from tests.test_ag2_runs import on_both, picking
from tests.test_example_agents import greenhouse_at
from waldiez.engine import Engine
from waldiez.engine.ag2 import Ag2Engine
from waldiez.engine.native import NativeRuntime
from waldiez.engine.native.support import UnsupportedTurnError
from waldiez.flow.model import JsonObject

if TYPE_CHECKING:
    from pydantic import JsonValue

    from waldiez.engine.native import Asker

#: An actor in the critic's place.
DESK: JsonObject = {"kind": "agent", "name": "Desk", "actor": "desk", "timeout_s": 5}
#: The writer and the desk, taking turns.
LINES: dict[str, list[Line]] = {"writer": ["v1", "v2"]}


def with_desk() -> JsonObject:
    """The writer and an actor, in turn, four turns."""
    raw = doc({"transitions": [], "default": {"kind": "round_robin"}})
    put(raw, "participants.critic", dict(DESK))
    return raw


async def test_an_actor_is_sent_the_last_message_and_its_reply_is_the_turn() -> None:
    actors: dict[str, list[object]] = {"desk": [{"ok": False, "why": "short"}, "fine"]}
    run, outcome = await on_both(with_desk(), LINES, actors=actors)
    turns = [(e["speaker"], e["text"]) for e in run.said() if e["event"] == "turn"]
    assert [speaker for speaker, _ in turns] == ["writer", "critic"] * 2
    assert json.loads(str(turns[1][1])) == {"ok": False, "why": "short"}
    assert run.actors.sent == [("desk", {"text": "v1"}, 5), ("desk", {"text": "v2"}, 5)]
    assert outcome.result == "fine"


async def test_an_actors_reply_that_is_not_json_is_its_text() -> None:
    run, outcome = await on_both(with_desk(), LINES, actors={"desk": [object(), ""]})
    turns = [str(e["text"]) for e in run.said() if e["event"] == "turn"]
    assert turns[1].startswith("<object object")
    assert (turns[3], outcome.result) == ("", "")


@pytest.mark.parametrize(
    ("raised", "reason"),
    [
        (TimeoutError(), "Desk: 'desk' did not answer in time"),
        (LookupError("no agent named 'desk'"), "Desk: 'desk': no agent named 'desk'"),
        (RuntimeError("it failed"), "Desk: 'desk': it failed"),
    ],
)
async def test_an_actor_that_cannot_answer_fails_the_conversation(
    raised: Exception, reason: str
) -> None:
    _, outcome = await on_both(with_desk(), LINES, actors={"desk": [raised]})
    assert outcome.failure is not None
    assert outcome.failure.reason == reason


async def test_an_actor_that_cannot_pick_fails_the_conversation() -> None:
    _, outcome = await on_both(
        picking({"participant": "desk"}), LINES, actors={"desk": [TimeoutError()]}
    )
    assert outcome.failure is not None
    assert outcome.failure.reason == "Desk: 'desk' did not answer in time"


async def test_an_actor_needs_a_way_to_be_asked() -> None:
    run = scripted(with_desk(), LINES)
    engine = Ag2Engine(run.flow, NativeRuntime(run.flow, None, run.resolve, {}, run.people))
    with pytest.raises(UnsupportedTurnError, match="agent participants without a way to ask"):
        _ = await engine.run({"text": "bees"})


def greenhouse(path: Path) -> "Asker":
    """The gardener example's greenhouse, asked as an actor, its state kept in ``path``."""
    ask = greenhouse_at(path)

    async def asker(actor: str, payload: "JsonValue", _timeout_s: float | None) -> object:
        assert actor == "greenhouse"
        assert isinstance(payload, dict)
        return ask(payload)

    return asker


async def test_the_gardener_waters_through_its_greenhouse_as_natively(tmp_path: Path) -> None:
    raw = read(EXAMPLES / "gardener" / "gardener.waldiez")
    orders = [
        {"water": "tomatoes", "litres": 10, "say": "The tomatoes are dry."},
        {"water": "", "litres": 0, "say": "All beds are well; the tomatoes were watered."},
    ]
    lines: dict[str, list[Line]] = {"gardener": [json.dumps(o) for o in orders]}
    given: JsonObject = {"text": "Do your round: water what is dry."}
    native = scripted(raw, lines)
    runtime = NativeRuntime(
        native.flow, None, native.resolve, {}, native.people, greenhouse(tmp_path / "native")
    )
    expected = await Engine(native.flow, runtime, native.listen).run(given)
    run = scripted(raw, lines)
    runtime = NativeRuntime(
        run.flow, None, run.resolve, {}, run.people, greenhouse(tmp_path / "ag2")
    )
    outcome = await Ag2Engine(run.flow, runtime, run.listen).run(given)
    assert run.said() == native.said()
    assert outcome.output == expected.output == {"text": orders[1]["say"]}
    told = [
        json.loads(str(e["text"]))["done"]
        for e in run.said()
        if e["event"] == "turn" and e["speaker"] == "greenhouse"
    ]
    assert told == ["nothing watered", "tomatoes given 10 litres"]  # how they are, then watered
