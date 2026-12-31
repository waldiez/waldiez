# SPDX-License-Identifier: Apache-2.0
"""Scripted models and people for runs on the AG2 engine: its routing with no models.

Each `llm` participant is given a model of its own (``model: <its id>``), so the
resolver hands each its own script; people are told apart by the name their
question says (``Your turn as <name>.``). A model's line is its text, or a turn
of a conformance fixture's script (`Line`): its text, and the handoff or finish
it makes, or the tools it calls (``calls``: name and arguments, each).
"""

import asyncio
import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, cast

from wactorz.agents.llm.base import ToolCall, ToolCompletion

import waldiez
from tests.conftest import node, obj
from waldiez.engine import Engine
from waldiez.engine.ag2 import Ag2Engine
from waldiez.engine.events import Event
from waldiez.engine.history import Message
from waldiez.engine.native import Completer, NativeRuntime, Question, ToolMessage
from waldiez.engine.tools import FINISH_TOOL, HANDOFF_TOOL, Toolset, ToolSpec
from waldiez.flow.model import Flow, JsonObject, Model

if TYPE_CHECKING:
    from pydantic import JsonValue

#: What each scripted call costs.
CALL_COST = 0.5
#: A model's scripted reply: its text, or a fixture's turn (``text``, ``handoff``,
#: ``finish``), or one that calls tools (``calls``: ``[name, arguments]`` each;
#: ``bare``: with no reply of the provider's own to give back); ``wait``: the
#: seconds it takes.
Line = str | JsonObject


@dataclass
class Scripted:
    """A participant's model, saying its scripted lines in order (the last one repeats)."""

    lines: list[Line]
    #: The system prompt of each call, in order.
    prompts: list[str] = field(default_factory=list[str])
    #: The messages of each call, in order.
    calls: list[list[ToolMessage]] = field(default_factory=list[list[ToolMessage]])
    #: The tools offered at each call, by name.
    offered: list[list[str]] = field(default_factory=list[list[str]])
    #: Raised by the next call instead of a line.
    problem: Exception | None = None
    #: The id of a call: the ``i``th of its ``n``th reply. Some providers' say only ``i``.
    ids: str = "call-{n}-{i}"

    def _next(self, messages: list[ToolMessage], system: str) -> JsonObject:
        if self.problem is not None:
            raise self.problem
        self.prompts.append(system)
        self.calls.append(messages)
        line = self.lines[min(len(self.prompts) - 1, len(self.lines) - 1)]
        return {"text": line} if isinstance(line, str) else line

    async def complete(
        self, messages: list[Message], system: str = "", **kwargs: float
    ) -> tuple[str, Mapping[str, object]]:
        """The next line's text, and its cost."""
        _ = kwargs
        line = self._next([dict[str, object](m) for m in messages], system)
        await asyncio.sleep(float(str(line.get("wait", 0))))
        return str(line["text"]), {"cost_usd": CALL_COST}

    async def complete_with_tools(
        self, messages: list[ToolMessage], tools: list[ToolSpec], system: str = "", **kwargs: float
    ) -> ToolCompletion:
        """The next line: its text, and the calls it makes (each of a tool offered)."""
        _ = kwargs
        self.offered.append([str(t["name"]) for t in tools])
        line = self._next(messages, system)
        await asyncio.sleep(float(str(line.get("wait", 0))))
        wanted: list[tuple[str, JsonObject]] = []
        if "handoff" in line:
            wanted.append((HANDOFF_TOOL, {"to": line["handoff"]}))
        if line.get("finish") is True:
            wanted.append((FINISH_TOOL, {}))
        calling = cast("list[list[JsonValue]]", line.get("calls", []))
        wanted += [(str(call[0]), obj(call[1])) for call in calling]
        n = len(self.prompts)
        calls = [
            ToolCall(self.ids.format(n=n, i=i), name, dict(args))
            for i, (name, args) in enumerate(wanted)
        ]
        said = {"role": "assistant", "content": line["text"], "calls": [c.id for c in calls]}
        return ToolCompletion(
            str(line["text"]),
            {"cost_usd": CALL_COST},
            calls,
            said if calls != [] and line.get("bare") is not True else None,
        )


@dataclass
class People:
    """Each person answers with their scripted lines, found by the question's name."""

    lines: dict[str, list[str]]
    names: dict[str, str]
    questions: list[Question] = field(default_factory=list[Question])
    asked: dict[str, int] = field(default_factory=dict[str, int])

    async def ask(self, question: Question, /) -> str:
        """The next line of the person the question is for (the first, when it names none)."""
        self.questions.append(question)
        name = question.text.removeprefix("Your turn as ").removesuffix(".")
        pid = self.names.get(name, next(iter(self.lines)))
        seen = self.asked.get(pid, 0)
        self.asked[pid] = seen + 1
        lines = self.lines[pid]
        return lines[min(seen, len(lines) - 1)]


@dataclass
class Actors:
    """Each actor answers with its scripted replies in turn (an exception: raised).

    It keeps what each was sent: the actor, the payload and the timeout.
    """

    replies: dict[str, list[object]]
    sent: list[tuple[str, "JsonValue", float | None]] = field(
        default_factory=list[tuple[str, "JsonValue", float | None]]
    )

    async def __call__(self, actor: str, payload: "JsonValue", timeout_s: float | None) -> object:
        """The actor's next reply, after its last one."""
        seen = sum(1 for sent in self.sent if sent[0] == actor)
        self.sent.append((actor, payload, timeout_s))
        replies = self.replies[actor]
        reply = replies[min(seen, len(replies) - 1)]
        if isinstance(reply, BaseException):
            raise reply
        return reply


@dataclass
class Scripts:
    """A flow made to run scripted: its models and its people."""

    flow: Flow
    llms: dict[str, Scripted]
    people: People
    #: The models that pick a speaker (``choose``), by their ids.
    pickers: dict[str, Scripted] = field(default_factory=dict[str, Scripted])
    actors: Actors = field(default_factory=lambda: Actors({}))
    events: list[Event] = field(default_factory=list[Event])

    def resolve(self, mid: str, _model: Model) -> Completer:
        """The model of participant ``mid``, or the picking model ``mid``: its own script."""
        return self.llms[mid] if mid in self.llms else self.pickers[mid]

    async def listen(self, event: Event) -> None:
        """Keep the event."""
        self.events.append(event)

    def engine(self, tools: Mapping[str, Toolset] | None = None) -> Ag2Engine:
        """The AG2 engine on these scripts, with the flow's ``tools``."""
        return Ag2Engine(self.flow, self.runtime(tools), self.listen)

    def native(self, tools: Mapping[str, Toolset] | None = None) -> Engine:
        """The native engine on these scripts, with the flow's ``tools``: to compare with."""
        return Engine(self.flow, self.runtime(tools), self.listen)

    def runtime(self, tools: Mapping[str, Toolset] | None = None) -> NativeRuntime:
        """What answers either: these scripts, with the flow's ``tools``."""
        given: Mapping[str, Toolset] = {} if tools is None else tools
        return NativeRuntime(self.flow, None, self.resolve, given, self.people, self.actors)

    def said(self) -> list[JsonObject]:
        """The events as published, with no costs."""
        found = [e.to_json() for e in self.events]
        for event in found:
            _ = event.pop("cost_usd", None)
            _ = event.pop("total_cost_usd", None)
        return found


def scripted(
    doc: JsonObject,
    lines: Mapping[str, list[Line]],
    picks: Mapping[str, list[str]] | None = None,
    actors: Mapping[str, list[object]] | None = None,
) -> Scripts:
    """``doc``'s flow with a model of its own per `llm` participant, saying ``lines``.

    ``picks``: each model that picks a speaker, by its id, saying its picks;
    ``actors``: each actor, by its name, answering with its replies.
    """
    raw = obj(cast("JsonValue", json.loads(json.dumps(doc))))
    models = obj(raw.setdefault("models", {}))
    llms: dict[str, Scripted] = {}
    people: dict[str, list[str]] = {}
    names: dict[str, str] = {}
    for pid, data in obj(raw["participants"]).items():
        part = obj(data)
        if part["kind"] == "llm":
            part["model"] = pid
            models[pid] = {"provider": "openai", "model": pid}
            llms[pid] = Scripted(list(lines.get(pid, [""])))
        else:
            people[pid] = [str(line) for line in lines.get(pid, [""])]
            names[str(part["name"])] = pid
    pickers: dict[str, Scripted] = {}
    given: Mapping[str, list[str]] = {} if picks is None else picks
    for mid, picked in given.items():
        models[mid] = {"provider": "openai", "model": mid}
        pickers[mid] = Scripted(list[Line](picked))
    replies = Actors({} if actors is None else dict(actors))
    return Scripts(waldiez.load(raw).flow, llms, People(people, names), pickers, replies)


def fixture_picks(fixture: JsonObject) -> dict[str, list[str]]:
    """A conformance fixture's picks by a model, by the model's id."""
    picks = obj(fixture.get("picks", {}))
    found: dict[str, list[str]] = {}
    for key, seq in picks.items():
        assert key.startswith("model:"), "only models pick in the fixtures"
        assert isinstance(seq, list)
        found[key.removeprefix("model:")] = [str(p) for p in seq]
    return found


def fixture_lines(fixture: JsonObject) -> dict[str, list[Line]]:
    """A conformance fixture's script: each model's turns, each person's answers."""
    people = {
        pid
        for pid, part in obj(node(fixture, "flow.participants")).items()
        if obj(part)["kind"] == "human"
    }
    found: dict[str, list[Line]] = {}
    for pid, replies in obj(fixture["script"]).items():
        assert isinstance(replies, list)
        turns = [obj(r) for r in replies]
        found[pid] = [str(t["text"]) for t in turns] if pid in people else list(turns)
    return found


__all__ = [
    "CALL_COST",
    "Line",
    "People",
    "Scripted",
    "Scripts",
    "fixture_lines",
    "fixture_picks",
    "scripted",
]
