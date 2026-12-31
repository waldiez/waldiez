# SPDX-License-Identifier: Apache-2.0
"""A flow on LangGraph: a ``StateGraph`` of its conversations, each a ``StateGraph`` of its own.

In a conversation's graph each participant is a node, which takes a turn and goes on to
whom its ``route`` says; two more run another conversation and pick a speaker. Each node
does one thing that cannot be done twice, so a run taken up from a checkpoint repeats
nothing that was done.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from functools import cached_property
from typing import TYPE_CHECKING, Protocol, cast

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.constants import END
from langgraph.types import Command, interrupt
from typing_extensions import override

from waldiez.export._workflow import routing, runs
from waldiez.export._workflow.kept import for_a_run
from waldiez.export._workflow.langgraph.graphs import Compiled, Graph, Node, Told
from waldiez.export._workflow.langgraph.speaking import Speaker
from waldiez.export._workflow.langgraph.states import (
    Given,
    Gives,
    State,
    Whole,
    after,
    changes,
    end_of,
    given_as,
    noted,
    pending,
    read,
    so_far,
)
from waldiez.export._workflow.parts import Ask, End, JsonObject, Participant, Question
from waldiez.export._workflow.routing import (
    Call,
    Conversation,
    Next,
    Pick,
    Taken,
    exits_of,
    keep,
    over,
    seen_by,
    without_model,
)
from waldiez.export._workflow.runs import Listen, Run, SoFar, Talk, unheard
from waldiez.export._workflow.templates import Names, as_text
from waldiez.export._workflow.terminal import Terminal

if TYPE_CHECKING:
    from langgraph.checkpoint.base import BaseCheckpointSaver
    from langgraph.graph.state import CompiledStateGraph  # pyright: ignore[reportMissingTypeStubs]  # as in graphs
    from pydantic import JsonValue

#: The nodes that are no participant's: no id has a bracket.
CALL, PICK = "(call)", "(pick)"
#: More steps than a conversation takes, whose turns are counted here (``max_turns``).
STEPS = 1_000_000


@dataclass(frozen=True)
class Picking:
    """A speaker asked who speaks next, as a model that its prompt is already given to."""

    speaker: Speaker
    names: Names


Model = BaseChatModel | Picking


@dataclass(frozen=True)
class Heard:
    """Who a run tells what happens, and who it asks its people through."""

    listen: Listen
    ask: Ask


@dataclass(frozen=True)
class Live:
    """A conversation being run: what its nodes work on."""

    run: Run[Model]
    talk: Talk[Model]


@dataclass(frozen=True)
class Flow(runs.Flow[Model]):
    """Conversations run one after the other, each seeing what those before it gave."""

    conversations: Mapping[str, Conversation[Model]]

    @override
    async def run(
        self, given: JsonObject, listen: Listen = unheard, ask: Ask | None = None
    ) -> JsonObject:
        """One run on the input ``given``: its ``done`` event, with the ``output``.

        ``listen`` is told each event. ``ask`` asks the people in it (by default, at the
        terminal), while the run waits: to have it stop for them instead, run its `graph`.
        """
        heard = Heard(listen, Terminal().ask if ask is None else ask)
        async with for_a_run():
            gives = await self._whole().compile().ainvoke({"input": given}, context=heard)
        return {"event": "done", **cast("JsonObject", gives)}

    def graph(
        self, checkpointer: "BaseCheckpointSaver[str] | bool | None" = None
    ) -> "CompiledStateGraph[Whole, Heard, Given, Gives]":  # pyrefly: ignore[bad-specialization]  # they are TypedDicts
        """The flow as a LangGraph graph, from ``{"input": {...}}`` to its ``output``.

        A person in it is asked with ``interrupt``: the run stops there, and goes on with
        ``Command(resume="the answer")``, for which it needs a ``checkpointer`` (LangGraph's
        server has its own). What happens is told on its ``custom`` stream. No time runs out
        while it is stopped: a deadline (``timeout_s``) then starts again.
        """
        compiled = cast("object", self._whole().compile(checkpointer))
        return cast("CompiledStateGraph[Whole, Heard, Given, Gives]", compiled)  # pyrefly: ignore[bad-specialization]  # as above

    def _whole(self) -> Graph[Whole, Heard]:
        """The graph of the whole flow: a node for each conversation of its sequence."""
        names = _named([*self.sequence], Whole)
        nodes: dict[str, tuple[Node[Whole, Heard], tuple[str, ...]]] = {}
        for n, (name, cid) in enumerate(zip(names, self.sequence, strict=True)):
            to = names[n + 1] if n + 1 < len(names) else None
            goes = (END,) if to is None else (to, END)
            nodes[name] = (self._node(cid, to, first=n == 0), goes)
        given = given_as(self.input_schema)
        return Graph(Whole, nodes, names[0], self.name, given=given, gives=Gives)

    def _node(self, cid: str, following: str | None, *, first: bool) -> Node[Whole, Heard]:
        """Conversation ``cid`` of the sequence, then the node ``following`` or the run's end."""

        async def converse(state: Whole, runtime: Told[Heard]) -> Command[str]:
            heard = cast("object", runtime.context)
            if not isinstance(heard, Heard):  # none, or a server's own: LangGraph's, the run's ids
                heard = Heard(_told_by(runtime.stream_writer), by_interrupt)
            done = SoFar(state["input"]) if first else so_far(state)
            if first:
                self.check(done.given)
            run = Run(self, heard.listen, heard.ask, turns=0 if first else state.get("turns", 0))
            if await run.next(done, cid) and following is not None:
                update = {"results": done.results, "previous": done.previous, "turns": run.turns}
                return Command(update=update, goto=following)
            gives = await run.done(done)
            return Command(update={key: gives[key] for key in Gives.__annotations__}, goto=END)

        return converse

    @cached_property
    def _graphs(self) -> dict[str, Compiled]:
        return {cid: graph_of(conv).compile() for cid, conv in self.conversations.items()}

    @override
    async def take_turns(self, run: Run[Model], talk: Talk[Model]) -> End:
        """The conversation's graph, to its end."""
        graph = self._graphs[talk.cid]
        live = Live(run, talk)
        state = await graph.ainvoke(changes(run, talk), {"recursion_limit": STEPS}, context=live)
        # Taken up once it had ended, no node of it has run: what was said is only in its state.
        read(cast("State", cast("object", state)), run, talk)
        return end_of(cast("JsonObject", state["ended"]))

    @override
    async def complete(self, model: Model, prompt: str, text: str) -> str:
        """What ``model`` says to ``text``, told ``prompt``."""
        if isinstance(model, Picking):
            asked: JsonObject = {"role": "user", "content": text}
            taken = await model.speaker.speak([asked], model.names, asked=prompt)
            return as_text(taken.value)
        return str((await model.ainvoke([SystemMessage(prompt), HumanMessage(text)])).text)


# ── people, and who is told ───────────────────────────────────────────────────


def _told_by(writer: Callable[[object], None]) -> Listen:
    """Tells what happens on a graph's ``custom`` stream."""

    async def listen(event: JsonObject) -> None:
        writer(event)

    return listen


async def by_interrupt(question: Question) -> str:
    """The answer a stopped run is resumed with: one of the options, when there are some."""
    options = [*question.options]
    asked: JsonObject = {"question": question.text, "context": question.context}
    if options != []:
        asked["options"] = [*options]
    while True:
        answer = as_text(cast("JsonValue", interrupt(asked))).strip()
        if answer in options or (options == [] and answer != ""):
            return answer
        asked = {**asked, "problem": f"{answer!r} is no answer to it"}


# ── a conversation's graph ────────────────────────────────────────────────────


def graph_of(conv: Conversation[Model]) -> Graph[State, Live]:
    """The graph of a conversation: a node for each participant, one for calls, one for picks."""
    ids = [*conv.participants]
    nodes = _Nodes(conv, dict(zip(ids, _named(ids, State), strict=True)))
    doing: dict[str, Node[State, Live]] = {n: nodes.turn_of(p) for p, n in nodes.names.items()}
    doing |= {CALL: nodes.call, PICK: nodes.pick}
    to = (*doing, END)
    made = {name: (node, to) for name, node in doing.items()}
    return Graph(State, made, nodes.names[conv.start], conv.name)


class _Typed(Protocol):
    """A ``TypedDict``."""

    __annotations__: dict[str, object]


def _named(ids: list[str], state: _Typed) -> list[str]:
    """A name for the node of each id: its own, unless it is taken (a graph's state has it)."""
    names: list[str] = []
    for each in ids:
        name = each
        while name in names or name in state.__annotations__:
            name += "_"
        names.append(name)
    return names


@dataclass(frozen=True)
class _Nodes:
    """The nodes of a conversation's graph."""

    conversation: Conversation[Model]
    #: Each participant's, by id.
    names: Mapping[str, str]

    def turn_of(self, pid: str) -> Node[State, Live]:
        """The node that takes a turn of participant ``pid``, if one may still be taken."""

        async def take(state: State, runtime: Told[Live]) -> Command[str]:
            run, talk = _live(state, runtime)
            end = over(run, talk, self.conversation.max_turns)
            if end is not None:
                return self._go(end, {}, run, talk)
            taken = await _turn(run, talk, pid)
            turn = await keep(run, talk, pid, taken)
            routed = noted(talk, taken)
            if taken.finish:
                following: Next = End("finish")
            else:
                following = self.conversation.route(turn) if taken.to is None else taken.to
            return self._go(following, routed, run, talk, known=len(state["said"]))

        return take

    async def call(self, state: State, runtime: Told[Live]) -> Command[str]:
        """The conversation the last route calls, run and told of."""
        run, talk = _live(state, runtime)
        routed = state["routed"]
        called = cast("Call", pending(routed, talk, self.conversation.route))
        failed = await routing.call(run, talk, called)
        by = str(cast("JsonObject", talk.last)["speaker"])
        following = after(called, by) if failed is None else failed
        routed = {**routed, "followed": cast("int", routed["followed"]) + 1}
        return self._go(following, routed, run, talk, known=len(state["said"]))

    async def pick(self, state: State, runtime: Told[Live]) -> Command[str]:
        """Who the last route has picked."""
        run, talk = _live(state, runtime)
        wanted = cast("Pick", pending(state["routed"], talk, self.conversation.route))
        by = wanted.by
        picker = Picking(by, talk.names()) if isinstance(by, Speaker) else by
        who = await run.pick(
            talk, wanted.among, cast("Participant | Model | None", picker), wanted.prompt
        )
        return self._go(who, state["routed"], run, talk, known=len(state["said"]))

    def _go(
        self,
        following: Next,
        routed: JsonObject,
        run: Run[Model],
        talk: Talk[Model],
        known: int | None = None,
    ) -> Command[str]:
        """On to ``following``, what is new in the conversation kept."""
        new = len(talk.said) if known is None else known
        if isinstance(following, End):
            return Command(update=changes(run, talk, new, routed, following), goto=END)
        to = CALL if isinstance(following, Call) else PICK
        if isinstance(following, str):
            to = self.names[following]
        return Command(update=changes(run, talk, new, routed), goto=to)


def _live(state: State, runtime: Told[Live]) -> tuple[Run[Model], Talk[Model]]:
    """The run and the conversation, where ``state`` says they are."""
    live = runtime.context
    read(state, live.run, live.talk)
    return live.run, live.talk


async def _turn(run: Run[Model], talk: Talk[Model], pid: str) -> Taken:
    """The turn of participant ``pid``."""
    part = talk.conversation.participants[pid]
    if not isinstance(part, Speaker):
        return await without_model(run, talk, part)
    said = seen_by(pid, talk.said, talk.voices)
    return await part.speak(said, talk.names(), exits_of(talk, part))


__all__ = ["Flow", "by_interrupt", "graph_of"]
