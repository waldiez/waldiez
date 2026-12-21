# SPDX-License-Identifier: Apache-2.0
"""What the flow's graphs keep between their nodes: JSON, which any checkpointer saves.

A conversation's nodes work on the run's own `Talk`, in memory. Each begins by reading the
state into it and ends by saying what is new: so a run taken up from a checkpoint, in
another process too, goes on from there.
"""

import json
import operator
from collections.abc import Callable
from typing import Annotated, cast

from pydantic import JsonValue, WithJsonSchema
from typing_extensions import TypedDict  # pydantic takes no other before Python 3.12

from waldiez.export._workflow.parts import End, JsonObject, M, Outcome
from waldiez.export._workflow.routing import Call, Next, Taken, Turn
from waldiez.export._workflow.runs import Run, Said, SoFar, Talk


class State(TypedDict):
    """A conversation, as its graph keeps it."""

    #: Its messages: who said each, by name and by id.
    said: Annotated[list[JsonObject], operator.add]
    context: JsonObject
    #: The turns it has taken, and the whole run.
    turn: int
    turns: int
    last: JsonObject | None
    value: JsonValue
    latest: JsonObject
    #: The last turn as its route was given it, and how far what that returned has been followed.
    routed: JsonObject
    #: How it ended, once it has.
    ended: JsonObject | None


class Given(TypedDict):
    """What a run of the flow is given."""

    #: The run's input.
    input: JsonObject


class Gives(TypedDict):
    """What a run of the flow gives back."""

    output: JsonObject
    #: ``success`` or ``failure``, the conversation the run ended in, and why it did.
    outcome: str
    conversation: str
    reason: str


def given_as(schema: JsonObject | None) -> type[object]:
    """`Given`, with ``input`` the flow's ``input_schema``: what a server shows of it.

    LangGraph's server tells it, and Studio draws its form from it. Left as an object a
    schema whose ``$ref`` would point elsewhere under ``input``, and when there is none.
    """
    if schema is None or '"$ref"' in json.dumps(schema):
        return Given

    class Given_(TypedDict):  # noqa: N801  # as LangGraph names it: Given
        """What a run of the flow is given."""

        #: The run's input.
        input: Annotated[JsonObject, WithJsonSchema(schema)]

    Given_.__name__ = "Given"
    return Given_


class Whole(Given, Gives, total=False):
    """A run of the flow, as its graph keeps it."""

    results: JsonObject
    previous: JsonValue
    turns: int


# ── a conversation's ──────────────────────────────────────────────────────────


def read(state: State, run: Run[M], talk: Talk[M]) -> None:
    """Put ``talk`` and ``run`` where ``state`` says they are."""
    talk.said = [Said(**cast("dict[str, str]", said)) for said in state["said"]]
    talk.context = dict(state["context"])
    talk.turn, run.turns = state["turn"], state["turns"]
    talk.last, talk.value = state["last"], state["value"]
    talk.latest = dict(state["latest"])


def changes(
    run: Run[M],
    talk: Talk[M],
    known: int = 0,
    routed: JsonObject | None = None,
    ended: End | None = None,
) -> State:
    """What a node says is new: all of ``talk``, but for its first ``known`` messages."""
    return {
        "said": [{"text": s.text, "name": s.name, "by": s.by} for s in talk.said[known:]],
        "context": dict(talk.context),
        "turn": talk.turn,
        "turns": run.turns,
        "last": talk.last,
        "value": talk.value,
        "latest": dict(talk.latest),
        "routed": {} if routed is None else routed,
        "ended": None if ended is None else {"reason": ended.reason, "outcome": ended.outcome},
    }


def noted(talk: Talk[M], taken: Taken) -> JsonObject:
    """The turn just ``taken`` as its route is given it, before the route changes the context."""
    return {"tools": [*taken.tools], "context": dict(talk.context), "followed": 0}


def pending(routed: JsonObject, talk: Talk[M], route: Callable[[Turn], Next]) -> Next:
    """What is still to be followed of what ``route`` returned for the last turn (`noted`).

    It is asked again: what it returns is code, not something to save. So a route depends
    on its turn alone.
    """
    context = dict(cast("JsonObject", routed["context"]))
    last = cast("JsonObject", talk.last)
    by, text = str(last["speaker"]), str(last["text"])
    tools = tuple(cast("list[str]", routed["tools"]))
    names = {**talk.names(), "context": context}
    following = route(Turn(by, text, tools, context, tuple(talk.conversation.participants), names))
    for _ in range(cast("int", routed["followed"])):
        following = after(cast("Call", following), by)
    return following


def after(called: Call, by: str) -> Next:
    """What comes after a conversation ``called`` when ``by`` spoke last."""
    return by if called.then is None else called.then


def end_of(ended: JsonObject) -> End:
    """An end, as a state keeps it."""
    return End(str(ended["reason"]), cast("Outcome", ended["outcome"]))


# ── the run's ─────────────────────────────────────────────────────────────────


def so_far(state: Whole) -> SoFar:
    """What the run's conversations came to, so far."""
    return SoFar(state["input"], dict(state.get("results", {})), previous=state.get("previous"))


__all__ = [
    "Given",
    "Gives",
    "State",
    "Whole",
    "after",
    "changes",
    "end_of",
    "given_as",
    "noted",
    "pending",
    "read",
    "so_far",
]
