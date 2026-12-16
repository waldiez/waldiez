# SPDX-License-Identifier: Apache-2.0
"""Scripted models and people for runs on the AG2 engine: its routing with no models.

Each `llm` participant is given a model of its own (``model: <its id>``), so the
resolver hands each its own script; people are told apart by the name their
question says (``Your turn as <name>.``).
"""

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, cast

import waldiez
from tests.conftest import obj
from waldiez.engine.ag2 import Ag2Engine
from waldiez.engine.events import Event
from waldiez.engine.history import Message
from waldiez.engine.native import Completer, Question, ToolCompletion, ToolMessage
from waldiez.engine.tools import ToolSpec
from waldiez.flow.model import Flow, JsonObject, Model

if TYPE_CHECKING:
    from pydantic import JsonValue

#: What each scripted call costs.
CALL_COST = 0.5


@dataclass
class Scripted:
    """A participant's model, saying its scripted lines in order (the last one repeats)."""

    lines: list[str]
    #: The system prompt of each call, in order.
    prompts: list[str] = field(default_factory=list[str])
    #: The messages of each call, in order.
    calls: list[list[Message]] = field(default_factory=list[list[Message]])
    #: Raised by the next call instead of a line.
    problem: Exception | None = None

    async def complete(
        self, messages: list[Message], system: str = "", **kwargs: float
    ) -> tuple[str, Mapping[str, object]]:
        """The next line, and its cost."""
        _ = kwargs
        if self.problem is not None:
            raise self.problem
        self.prompts.append(system)
        self.calls.append(messages)
        line = self.lines[min(len(self.prompts) - 1, len(self.lines) - 1)]
        return line, {"cost_usd": CALL_COST}

    async def complete_with_tools(
        self, messages: list[ToolMessage], tools: list[ToolSpec], system: str = "", **kwargs: float
    ) -> ToolCompletion:
        """Not called: this stage offers no tools."""
        _ = messages, tools, system, kwargs
        raise NotImplementedError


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
class Scripts:
    """A flow made to run scripted: its models and its people."""

    flow: Flow
    llms: dict[str, Scripted]
    people: People
    events: list[Event] = field(default_factory=list[Event])

    def resolve(self, mid: str, _model: Model) -> Completer:
        """The model of participant ``mid``: its own script."""
        return self.llms[mid]

    async def listen(self, event: Event) -> None:
        """Keep the event."""
        self.events.append(event)

    def engine(self) -> Ag2Engine:
        """The AG2 engine on these scripts."""
        return Ag2Engine(self.flow, None, self.resolve, self.people, self.listen)

    def said(self) -> list[JsonObject]:
        """The events as published, with no costs."""
        found = [e.to_json() for e in self.events]
        for event in found:
            _ = event.pop("cost_usd", None)
            _ = event.pop("total_cost_usd", None)
        return found


def scripted(doc: JsonObject, lines: Mapping[str, list[str]]) -> Scripts:
    """``doc``'s flow with a model of its own per `llm` participant, saying ``lines``."""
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
            people[pid] = list(lines.get(pid, [""]))
            names[str(part["name"])] = pid
    return Scripts(waldiez.load(raw).flow, llms, People(people, names))


def fixture_lines(fixture: JsonObject) -> dict[str, list[str]]:
    """A conformance fixture's script: each participant's lines."""
    found: dict[str, list[str]] = {}
    for pid, replies in obj(fixture["script"]).items():
        assert isinstance(replies, list)
        found[pid] = [str(obj(r)["text"]) for r in replies]
    return found


__all__ = ["CALL_COST", "People", "Scripted", "Scripts", "fixture_lines", "scripted"]
