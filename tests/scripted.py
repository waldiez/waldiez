# SPDX-License-Identifier: Apache-2.0
"""A runtime that replays scripted replies: the routing core with no models."""

from dataclasses import dataclass, field
from typing import TypeVar

from pydantic import JsonValue

from tests.conftest import obj
from waldiez.engine import (
    ChooseRequest,
    Event,
    Picked,
    Reply,
    SpeakRequest,
    SummaryRequest,
    Written,
)
from waldiez.flow.model import ByModel, JsonObject

T = TypeVar("T")


def reply_from(data: JsonValue) -> Reply:
    """A Reply from a fixture's scripted reply."""
    d = obj(data)
    text, handoff, tools = d.get("text"), d.get("handoff"), d.get("tools", [])
    assert isinstance(text, str)
    assert handoff is None or isinstance(handoff, str)
    assert isinstance(tools, list)
    return Reply(
        text=text,
        value=d.get("value"),
        handoff=handoff,
        finish=d.get("finish") is True,
        tools=tuple(str(t) for t in tools),
    )


@dataclass
class Scripted:
    """Each participant says its next scripted line (the last one repeats)."""

    script: dict[str, list[Reply]]
    picks: dict[str, list[str]] = field(default_factory=dict[str, list[str]])
    seen: dict[str, int] = field(default_factory=dict[str, int])
    requests: list[SpeakRequest] = field(default_factory=list[SpeakRequest])
    events: list[Event] = field(default_factory=list[Event])

    async def speak(self, request: SpeakRequest) -> Reply:
        self.requests.append(request)
        return self._next(request.participant_id, self.script)

    async def choose(self, request: ChooseRequest) -> Picked:
        by = request.by
        key = f"model:{by.model}" if isinstance(by, ByModel) else f"participant:{by.participant}"
        return Picked(self._next(key, self.picks))

    async def summarize(self, request: SummaryRequest) -> Written:
        said = [e for e in request.history if e.kind == "turn"]
        return Written(f"<summary of {len(said)} turns>")

    async def listen(self, event: Event) -> None:
        self.events.append(event)

    def _next(self, key: str, lines: dict[str, list[T]]) -> T:
        i = self.seen.get(key, 0)
        self.seen[key] = i + 1
        return lines[key][min(i, len(lines[key]) - 1)]


def from_fixture(fixture: JsonObject) -> Scripted:
    """The scripted runtime a conformance fixture describes."""
    script = obj(fixture["script"])
    picks = obj(fixture["picks"])
    return Scripted(
        script={pid: [reply_from(r) for r in _list(lines)] for pid, lines in script.items()},
        picks={key: [str(p) for p in _list(seq)] for key, seq in picks.items()},
    )


def _list(value: JsonValue) -> list[JsonValue]:
    assert isinstance(value, list)
    return value
