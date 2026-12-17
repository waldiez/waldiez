# SPDX-License-Identifier: Apache-2.0
"""The LangGraph engine: a flow's conversations run as LangGraph graphs.

A flow written for it (``"engine": "langgraph"``), or run with ``--engine
langgraph``, has each conversation compiled to a ``StateGraph``: a node per
participant, whose turn it takes and whose ``Command`` goes to the next
speaker's, or to the graph's end. A sub-conversation is a graph of its own, run
inside the node that called it, and a pick of the next speaker (``choose``) is
made in the node of the one who spoke: a LangGraph node may do both.

In a node, the turn and its routing are the routing core's
(`waldiez.engine.core`), so a run here says, asks and costs what it does on the
native engine, and is journaled, resumed and stepped as there. The run's state
is the core's too. The graph's (`State`) is what LangGraph is told of it: what
its traces show of each node, when LangSmith's are turned on (``LANGSMITH_TRACING``,
which sends them, with all that was said, to LangSmith).

Needs the ``langgraph`` extra (``pip install "waldiez[langgraph]"``); nothing
else in waldiez imports this module unless a run asks for it.
"""

import operator
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Annotated, NoReturn, Protocol, TypedDict, cast

from langgraph.graph import END, START, StateGraph  # pyright: ignore[reportMissingTypeStubs]  # typed, but in a namespace package
from langgraph.types import Command
from typing_extensions import override

from waldiez.engine.core import Engine, Run
from waldiez.engine.ends import EndedError
from waldiez.engine.runtime import Entry, EntryKind
from waldiez.flow.model import JsonObject, Outcome


class Said(TypedDict):
    """One message of the conversation's transcript (`waldiez.engine.runtime.Entry`)."""

    kind: EntryKind
    speaker: str
    text: str


class End(TypedDict):
    """How the conversation ended (`EndedError`)."""

    reason: str
    outcome: Outcome


class State(TypedDict):
    """A conversation as its graph has it, after each node."""

    said: Annotated[list[Said], operator.add]
    context: JsonObject
    turn: int
    ended: End | None


#: A node's function: the state as it finds it, to what it changes and where it goes.
Node = Callable[[State], Awaitable[Command[str]]]


class Compiled(Protocol):
    """What is used of LangGraph's compiled graph, whose own types leave parts unknown."""

    async def ainvoke(self, state: State, config: dict[str, int], /) -> State:
        """The state the graph ends with, from ``state``."""
        ...


class Graph(Protocol):
    """What is used of LangGraph's ``StateGraph``, whose own types leave parts unknown."""

    def add_node(self, name: str, action: Node, /) -> object:
        """A node named ``name``, which ``action`` runs."""
        ...

    def add_edge(self, start: str, end: str, /) -> object:
        """An edge always taken."""
        ...

    def compile(self, *, name: str) -> Compiled:
        """The graph, ready to run; its traces are under ``name``."""
        ...


def node(pid: str) -> str:
    """The node of participant ``pid``.

    With an ``@``, which no id has: LangGraph refuses a node named as a key of
    the state is, and a participant may have any of those for its id.
    """
    return f"@{pid}"


def _said(entries: list[Entry]) -> list[Said]:
    return [{"kind": e.kind, "speaker": e.speaker, "text": e.text} for e in entries]


@dataclass
class LangGraphEngine(Engine):
    """Runs a loaded flow's sequence on a runtime, each conversation's turns passed by LangGraph."""

    @override
    async def _loop(self, run: Run) -> NoReturn:
        """Its turns, each a node of the conversation's graph, until one ends it."""

        async def turn(_state: State) -> Command[str]:
            known = len(run.history)
            ended: End | None = None
            try:
                await self._turn(run)
            except EndedError as end:
                ended = {"reason": end.reason, "outcome": end.outcome}
            update: State = {
                "said": _said(run.history[known:]),
                "context": dict(run.context),
                "turn": run.turn,
                "ended": ended,
            }
            return Command(update=update, goto=node(run.speaker) if ended is None else END)

        graph = cast("Graph", cast("object", StateGraph(State)))  # pyrefly: ignore[bad-specialization]  # it takes a TypedDict
        for pid in run.conv.participants:
            _ = graph.add_node(node(pid), turn)
        _ = graph.add_edge(START, node(run.speaker))
        opening: State = {
            "said": _said(run.history),
            "context": dict(run.context),
            "turn": run.turn,
            "ended": None,
        }
        # The core ends the conversation, at its turn cap at the latest: a node for each turn,
        # one that finds the cap reached, and the step in which LangGraph finds it is over.
        config = {"recursion_limit": run.conv.turn_cap + 2}
        name = run.cid if run.conv.name is None else run.conv.name
        final = await graph.compile(name=name).ainvoke(opening, config)
        ended = cast("End", final["ended"])  # the only way to the graph's end
        raise EndedError(ended["reason"], ended["outcome"])


__all__ = ["End", "LangGraphEngine", "Said", "State", "node"]
