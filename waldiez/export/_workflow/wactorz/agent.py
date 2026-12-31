# SPDX-License-Identifier: Apache-2.0
"""An agent: a name, a prompt and a model of wactorz's, with the tools it may call.

It works with or without a flow: ``reply = await agent.ask("Hello!")``.
"""

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, cast

from pydantic import JsonValue

from waldiez.export._workflow.parts import JsonObject, TurnFailedError, failure
from waldiez.export._workflow.replies import (
    MAX_TOOL_ROUNDS,
    NO_REPLY,
    REPLY_RETRIES,
    again,
    in_json,
    mismatch,
    read_reply,
    schema_problems,
)
from waldiez.export._workflow.routing import Exit
from waldiez.export._workflow.templates import as_text
from waldiez.export._workflow.wactorz.models import Message, Model, Spec, cost
from waldiez.export._workflow.wactorz.tools import Offered, Tool, offered

if TYPE_CHECKING:
    from wactorz.agents.llm.base import ToolCall

    from waldiez.export._workflow.servers import Server


@dataclass(frozen=True)
class Reply:
    """What an agent answered."""

    text: str
    #: The object of a structured reply; else the text.
    value: JsonValue
    #: The tools it called, each once.
    tools: tuple[str, ...] = ()
    cost_usd: float = 0.0
    #: The `Exit` it took, and the arguments it gave.
    exit: tuple[str, JsonObject] | None = None


@dataclass(frozen=True)
class Agent:
    """An agent, whose replies are a model's."""

    name: str
    prompt: str
    model: Model
    tools: "Sequence[Tool | Server]" = ()
    #: The JSON Schema its replies match; by default they are text.
    response_schema: JsonObject | None = None

    async def ask(
        self,
        messages: str | Sequence[Message],
        *,
        prompt: str | None = None,
        exits: Sequence[Exit] = (),
    ) -> Reply:
        """Its answer to ``messages``: the last one's text, or a whole conversation.

        ``prompt`` is used in place of its own. It calls its tools as it needs to, and
        one of ``exits`` to end its turn with that.
        """
        schema = self.response_schema
        system = self.prompt if prompt is None else prompt
        if schema is not None:
            system = f"{system}\n\n{in_json(schema)}"
        said: list[Message] = (
            [{"role": "user", "content": messages}] if isinstance(messages, str) else [*messages]
        )
        retries = 0
        async with offered(self.tools) as own:
            turn = _Asking(self, system, said, own, exits)
            while True:
                text = await turn.reply()
                if schema is None or turn.exit is not None:
                    return turn.done(text, text)
                value, problems = read_reply(schema, text)
                if problems == []:
                    return turn.done(json.dumps(value, ensure_ascii=False), value)
                if retries == REPLY_RETRIES:
                    raise mismatch(self.name, problems)
                retries += 1
                turn.say("assistant", text if text.strip() != "" else NO_REPLY)
                turn.say("user", again(problems))


class _Asking:
    """One turn: what its model has been told, and what it has done."""

    def __init__(
        self,
        agent: Agent,
        system: str,
        messages: list[Message],
        own: Mapping[str, Offered],
        exits: Sequence[Exit],
    ) -> None:
        self._who: str = agent.name
        self._model: Model = agent.model
        self._system: str = system
        self._messages: list[Message] = messages
        self._own: Mapping[str, Offered] = own
        self._exits: dict[str, Exit] = {each.name: each for each in exits}
        self._specs: list[Spec] = [
            *(
                {"name": e.name, "description": e.description, "parameters": e.parameters}
                for e in exits
            ),
            *(each.spec for each in own.values()),
        ]
        self._called: list[str] = []
        self._cost: float = 0.0
        self.exit: tuple[str, JsonObject] | None = None

    def say(self, role: str, text: str) -> None:
        """One more message, for the next reply."""
        self._messages.append({"role": role, "content": text})

    def done(self, text: str, value: JsonValue) -> Reply:
        """The turn taken, with this reply."""
        return Reply(text, value, tuple(dict.fromkeys(self._called)), self._cost, self.exit)

    async def reply(self) -> str:
        """What the model says, once it has no more tools to call."""
        text = ""
        for left in reversed(range(MAX_TOOL_ROUNDS)):
            reply = await self._model.reply(self._messages, self._system, self._specs)
            self._cost += cost(reply.usage)
            text = reply.content
            if reply.tool_calls == []:
                return text
            if left == 0 and all(call.name in self._own for call in reply.tool_calls):
                break  # called, nobody would read what they return
            answers = [await self._answer(call) for call in reply.tool_calls if self.exit is None]
            if self.exit is not None:
                return text
            if reply.assistant_message is not None:
                self._messages.append(dict(reply.assistant_message))
            self._messages.extend(answers)
        raise TurnFailedError.still_calling(self._who, MAX_TOOL_ROUNDS)

    async def _answer(self, call: "ToolCall") -> Message:
        """The message that answers a tool's call: what it returned, or what went wrong."""
        answer: Message = {"role": "tool", "tool_call_id": call.id, "name": call.name}
        arguments = cast("JsonObject", call.arguments)
        if call.name in self._exits:
            wrong = schema_problems(self._exits[call.name].parameters, arguments)
            if wrong == []:
                self.exit = (call.name, arguments)
            return {**answer, "content": "; ".join(wrong), "is_error": True}
        if call.name not in self._own:
            return {**answer, "content": f"there is no tool {call.name!r} here", "is_error": True}
        own = self._own[call.name]
        self._called.append(own.tool)
        try:
            return {**answer, "content": as_text(await own.call(arguments))}
        except Exception as problem:  # noqa: BLE001  # whatever went wrong is the model's to read
            return {**answer, "content": failure(problem), "is_error": True}


__all__ = ["Agent", "Reply"]
