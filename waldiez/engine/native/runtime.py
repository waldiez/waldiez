# SPDX-License-Identifier: Apache-2.0
"""The native runtime itself: each kind of turn, choice and summary."""

import asyncio
import json
from collections.abc import Awaitable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import cached_property
from typing import TypeVar, cast

from pydantic import JsonValue

from waldiez.engine.history import NO_REPLY, Labels, Message, project, transcript
from waldiez.engine.runtime import (
    ChooseRequest,
    Entry,
    Picked,
    Reply,
    SpeakRequest,
    SummaryRequest,
    TurnFailedError,
    Written,
)
from waldiez.engine.tools import FINISH_TOOL, HANDOFF_TOOL, ToolError, Toolset, ToolSpec
from waldiez.flow.model import (
    AgentParticipant,
    ByModel,
    Flow,
    FunctionParticipant,
    HumanParticipant,
    JsonSchema,
    LlmParticipant,
    Model,
)
from waldiez.flow.replies import NAMED_PROBLEMS, mismatch, reply_problems
from waldiez.flow.templates import Names, as_text, render, render_object
from waldiez.flow.values import strict_json

from .picks import person_question, pick_again, pick_system, picked, said_last
from .ports import Asker, Completer, ModelResolver, Operator, Question, ToolCall, ToolMessage
from .support import (
    FINISH_OPTION,
    HAND_OFF_TO,
    NoSystemModelError,
    UnsupportedModelError,
    UnsupportedTurnError,
    own_options,
    person_options,
)

T = TypeVar("T")

#: How many replies one turn may ask of its model when it calls tools. Each
#: round answers the calls of the one before; a turn whose model is still
#: calling tools after the last round ends on that reply's text.
MAX_TOOL_ROUNDS = 10

#: How many times a structured reply that does not match its schema is asked
#: for again before the turn fails.
REPLY_RETRIES = 2
#: Added to the system prompt of a participant with a ``response_schema``,
#: followed by the schema.
REPLY_AS_JSON = (
    "Your reply is one JSON object and nothing else: no words around it and no code"
    " fence. It matches this JSON Schema:"
)
#: Sent back to the model when its structured reply does not match: ``.format(problems)``.
REPLY_AGAIN = (
    "That reply does not match the JSON Schema: {}. Reply again, with only the JSON object."
)

#: The summary prompt of a ``summary`` result that names none.
DEFAULT_SUMMARY_PROMPT = (
    "Summarize the conversation above: what was decided, and what is left open."
)

#: What a person choosing the speaker is asked when the `choose` has no prompt,
#: followed by the candidates and their descriptions.


@dataclass
class NativeRuntime:
    """Makes turns, model choices and summaries with wactorz providers, people and actors."""

    flow: Flow
    #: The system's provider: what ``{"provider": "system"}`` means (``me.llm``).
    #: None for a runtime without one, which refuses every call that needs it.
    system: Completer | None
    #: Providers for the flow's other models; None refuses them.
    resolve: ModelResolver | None = None
    #: The flow's tools by id, made by `waldiez.tools.resolve`.
    tools: Mapping[str, Toolset] = field(default_factory=dict[str, Toolset])
    #: Asks the person a `human` participant's question; None refuses such turns.
    operator: Operator | None = None
    #: Asks an `agent` participant's actor; None refuses such turns.
    asker: Asker | None = None
    #: What the answer being given has cost so far; what one that was cut off did.
    _paid: float = field(default=0.0, init=False)
    _unanswered: float = field(default=0.0, init=False)

    async def speak(self, request: SpeakRequest) -> Reply:
        """One participant's turn."""
        return await self._answer(self._turn(request))

    def take_unanswered(self) -> float:
        """What was paid for an answer that was cut off, once."""
        paid, self._unanswered = self._unanswered, 0.0
        return paid

    async def _answer(self, answer: Awaitable[T]) -> T:
        """``answer``; what it had cost is kept if it is cut off."""
        self._paid = 0.0
        try:
            return await answer
        except asyncio.CancelledError:
            self._unanswered = self._paid
            raise

    def _cost(self, usage: Mapping[str, object]) -> float:
        """What a model call cost, counted towards the answer being given."""
        cost = usage_cost(usage)
        self._paid += cost
        return cost

    async def _turn(self, request: SpeakRequest) -> Reply:
        part = request.participant
        if isinstance(part, FunctionParticipant):
            return await self._function(part, request)
        if isinstance(part, HumanParticipant):
            return await self._human(part, request)
        if isinstance(part, AgentParticipant):
            return await self._agent(part, request)
        return await self._llm(part, request)

    async def _llm(self, part: LlmParticipant, request: SpeakRequest) -> Reply:
        """An `llm` participant's turn: a reply, with tools when it has any."""
        prompt = part.prompt if isinstance(part.prompt, str) else "\n".join(part.prompt)
        system = as_text(render(prompt, request.names))
        schema = part.response_schema
        if schema is not None:
            system = f"{system}\n\n{REPLY_AS_JSON}\n{json.dumps(schema, ensure_ascii=False)}"
        own = self._own_tools(part)
        offered = {str(spec["name"]): tid for tid, t in own.items() for spec in t.specs}
        completer, params = self.model(part.model)
        ask = _Ask(
            completer,
            [*self.engine_tools(request), *(s for t in own.values() for s in t.specs)],
            system,
            params,
            _Turn(request, offered),
        )
        messages: list[ToolMessage] = [
            dict(m) for m in project(request.history, request.participant_id, self.labels)
        ]
        if schema is None:
            return await self._reply(ask, messages)
        return await self._structured(part.name, schema, ask, messages)

    async def _structured(
        self, who: str, schema: JsonSchema, ask: "_Ask", messages: list[ToolMessage]
    ) -> Reply:
        """A reply that is an object matching ``schema``, asked again while it is not.

        Each attempt goes on from the one before, its tool calls and their
        results included, so the model is told what was wrong with its reply
        rather than made to call its tools again.
        """
        cost = 0.0
        retries = 0
        while True:
            reply = await self._reply(ask, messages)
            cost += reply.cost_usd
            value, problems = structured_value(schema, reply.text)
            if problems == []:
                text = json.dumps(value, ensure_ascii=False)
                return Reply(text=text, value=value, tools=ask.turn.called(), cost_usd=cost)
            if retries == REPLY_RETRIES:
                raise TurnFailedError(mismatch(who, problems), cost_usd=cost)
            retries += 1
            again = REPLY_AGAIN.format("; ".join(problems[:NAMED_PROBLEMS]))
            said = reply.text.strip()
            messages.extend(
                (
                    {"role": "assistant", "content": said if said != "" else NO_REPLY},
                    {"role": "user", "content": again},
                )
            )

    async def _reply(self, ask: "_Ask", messages: list[ToolMessage]) -> Reply:
        """The model's reply to ``messages``: one completion, or a tool-calling turn.

        A tool-calling turn adds its exchange (the model's calls, their results)
        to ``messages``; without tools there is none, and ``messages`` is only
        what was said.
        """
        if ask.tools == []:
            said: list[Message] = [
                {"role": str(m["role"]), "content": str(m["content"])} for m in messages
            ]
            text, usage = await ask.completer.complete(said, ask.system, **ask.params)
            return Reply(text=text, cost_usd=self._cost(usage))
        return await self._with_tools(ask, messages)

    async def _function(self, part: FunctionParticipant, request: SpeakRequest) -> Reply:
        """A `function` participant's turn: its tool, called once with its rendered args."""
        value = await self._call_function(part, request.names)
        return Reply(text=as_text(value), value=value, tools=(part.tool,))

    async def _call_function(self, part: FunctionParticipant, names: Names) -> JsonValue:
        """A `function` participant's tool, called once with its args rendered on ``names``."""
        return await call_function(part, self._toolset(part.tool), names)

    async def _human(self, part: HumanParticipant, request: SpeakRequest) -> Reply:
        """A `human` participant's turn: a question, answered with an option or in words."""
        if self.operator is None:
            raise UnsupportedTurnError.no_operator()
        names = {pid: self.flow.participants[pid].name for pid in request.handoffs}
        ends = {HAND_OFF_TO.format(names[pid]): pid for pid in request.handoffs}
        own = own_options(part)
        options = person_options(part, list(names.values()), can_finish=request.can_finish)
        text = (
            f"Your turn as {part.name}."
            if part.prompt is None
            else as_text(render(part.prompt, request.names))
        )
        question = Question(text, options, said_last(request.history, self.labels), part.timeout_s)
        try:
            answer = (await self.operator.ask(question)).strip()
        except TimeoutError:
            raise TurnFailedError.no_answer(part.name, part.timeout_s) from None
        if answer in ends and answer not in own:
            return Reply(text="", handoff=ends[answer])
        if answer == FINISH_OPTION and request.can_finish and answer not in own:
            return Reply(text="", finish=True)
        return Reply(text=answer, value=answer)

    async def _agent(self, part: AgentParticipant, request: SpeakRequest) -> Reply:
        """An `agent` participant's turn: a task to its actor, whose reply is the turn."""
        value = await ask_actor(self.asker, part, {"text": _last_text(request.history)})
        return Reply(text=as_text(value), value=value)

    def _own_tools(self, part: LlmParticipant) -> dict[str, Toolset]:
        return {tid: self._toolset(tid) for tid in part.tools}

    def _toolset(self, tid: str) -> Toolset:
        toolset = self.tools.get(tid)
        if toolset is None:
            raise UnsupportedTurnError.missing_tool(tid)
        return toolset

    def engine_tools(self, request: SpeakRequest) -> list[ToolSpec]:
        """The handoff and finish tools a turn is offered, if any."""
        return routing_tools(self.flow, request.handoffs, can_finish=request.can_finish)

    async def _with_tools(self, ask: "_Ask", messages: list[ToolMessage]) -> Reply:
        """A turn whose model is offered tools: answered until it stops calling them."""
        turn = ask.turn
        cost = 0.0
        text = ""
        for left in reversed(range(MAX_TOOL_ROUNDS)):
            reply = await ask.completer.complete_with_tools(
                messages, ask.tools, ask.system, **ask.params
            )
            cost += self._cost(reply.usage)
            text = reply.content
            if len(reply.tool_calls) == 0:
                return Reply(text=text, cost_usd=cost, tools=turn.called())
            if left == 0 and all(call.name in turn.offered for call in reply.tool_calls):
                break  # run, their results would be read by nobody
            results: list[ToolMessage] = []
            for call in reply.tool_calls:
                tid = turn.offered.get(call.name)
                if tid is None:
                    ended = _ending(call, turn.request)
                    if isinstance(ended, Reply):
                        return replace(ended, text=text, cost_usd=cost, tools=turn.called())
                    results.append(_result(call, ended, error=True))
                    continue
                turn.calls.append(tid)
                try:
                    value = await self.tools[tid].call(call.name, call.arguments)
                except ToolError as problem:
                    results.append(_result(call, str(problem), error=True))
                else:
                    results.append(_result(call, as_text(value)))
            if reply.assistant_message is not None:
                messages.append(dict(reply.assistant_message))
            messages.extend(results)
        who = self.labels.participants[turn.request.participant_id]
        raise TurnFailedError.still_calling(who, MAX_TOOL_ROUNDS, cost)

    async def choose(self, request: ChooseRequest) -> Picked:
        """The next speaker, picked by a model or a participant (the core checks the pick)."""
        return await self._answer(self._pick(request))

    async def _pick(self, request: ChooseRequest) -> Picked:
        by = request.by
        if isinstance(by, ByModel):
            return await self._model_pick(by.model, [], request)
        part = self.flow.participants[by.participant]
        if isinstance(part, LlmParticipant):
            prompt = part.prompt if isinstance(part.prompt, str) else "\n".join(part.prompt)
            return await self._model_pick(part.model, [prompt], request)
        if isinstance(part, HumanParticipant):
            return Picked(await self._person_pick(part, request))
        if isinstance(part, FunctionParticipant):
            return Picked(as_text(await self._call_function(part, request.names)).strip())
        payload: JsonValue = {"text": _last_text(request.history), "among": list(request.among)}
        return Picked(as_text(await ask_actor(self.asker, part, payload)).strip())

    async def _model_pick(
        self, model_id: str | None, prompts: list[str], request: ChooseRequest
    ) -> Picked:
        """A model's pick: ``prompts`` (rendered), the choice's own, then the candidates."""
        system = pick_system(prompts, request, self.labels)
        content = transcript(request.history, self.labels)
        completer, params = self.model(model_id)
        cost, pick, again = 0.0, "", ""
        for _ in range(1 + REPLY_RETRIES):
            text, usage = await completer.complete(
                [{"role": "user", "content": content + again}], system, **params
            )
            cost += self._cost(usage)
            pick = picked(text, request.among, self.labels)
            if pick in request.among:
                break
            again = pick_again(text, request.among)
        return Picked(pick, cost)

    async def _person_pick(self, part: HumanParticipant, request: ChooseRequest) -> str:
        """A person's pick, among the candidates' names (an unknown answer is passed on)."""
        if self.operator is None:
            raise UnsupportedTurnError.no_operator()
        question, ids = person_question(part, request, self.labels)
        try:
            answer = (await self.operator.ask(question)).strip()
        except TimeoutError:
            raise TurnFailedError.no_answer(part.name, part.timeout_s) from None
        return ids.get(answer, answer)

    async def summarize(self, request: SummaryRequest) -> Written:
        """A conversation's result, written by a model from its transcript."""
        return await self._answer(self._written(request))

    async def _written(self, request: SummaryRequest) -> Written:
        summary = request.summary
        prompt = DEFAULT_SUMMARY_PROMPT if summary.prompt is None else summary.prompt
        system = as_text(render(prompt, request.names))
        content = transcript(request.history, self.labels)
        completer, params = self.model(summary.model)
        text, usage = await completer.complete(
            [{"role": "user", "content": content}], system, **params
        )
        return Written(text, self._cost(usage))

    def model(self, model_id: str | None) -> tuple[Completer, dict[str, float]]:
        """The provider and call parameters for a model id (None: the flow's default)."""
        return completer_for(self.flow, model_id, self.system, self.resolve)

    @cached_property
    def labels(self) -> Labels:
        """How this flow's transcripts name participants and conversations."""
        return Labels.of(self.flow)


def _last_text(history: tuple[Entry, ...]) -> str:
    """The text of the last message, or nothing before the first."""
    return history[-1].text if history != () else ""


async def call_function(part: FunctionParticipant, toolset: Toolset, names: Names) -> JsonValue:
    """What ``part``'s tool returns for its args, rendered on ``names``.

    One that fails fails the turn (`TurnFailedError`).
    """
    args = render_object(part.call_args, names)
    try:
        return await toolset.call(str(toolset.specs[0]["name"]), args)
    except ToolError as problem:
        raise TurnFailedError.tool_failed(part.name, problem) from problem


async def ask_actor(asker: Asker | None, part: AgentParticipant, payload: JsonValue) -> JsonValue:
    """``payload`` sent to an `agent` participant's actor through ``asker``; its reply, as JSON.

    An actor that does not answer in time, is missing, is not taking tasks, or
    answers with an error fails the turn (`TurnFailedError`); with no ``asker``
    the turn cannot be made at all (`UnsupportedTurnError`).
    """
    if asker is None:
        raise UnsupportedTurnError.no_asker()
    try:
        got = await asker(part.actor, payload, part.timeout_s)
    except TimeoutError:
        raise TurnFailedError.actor_silent(part.name, part.actor) from None
    except (LookupError, RuntimeError) as problem:  # missing, not taking tasks, or failed
        raise TurnFailedError.actor_failed(part.name, part.actor, problem) from None
    return _json(got)


def _json(value: object) -> JsonValue:
    """An actor's reply as JSON: as it is when it is JSON, else its text."""
    try:
        return cast("JsonValue", json.loads(json.dumps(value)))
    except (TypeError, ValueError):
        return str(value)


def completer_for(
    flow: Flow, model_id: str | None, system: Completer | None, resolve: ModelResolver | None
) -> tuple[Completer, dict[str, float]]:
    """The provider and call parameters for a model id (None: the flow's default).

    The system's model is ``system``; any other is made by ``resolve``. Raises
    `NoSystemModelError` or `UnsupportedModelError` when the one needed was not given.
    """
    found = flow.model_for(model_id)
    if found is None:  # no such model, and no `default`: the system's
        return _given(system), {}
    chosen, model = found
    params = model_params(model)
    if model.provider == "system":
        return _given(system), params
    if resolve is None:
        raise UnsupportedModelError(chosen, model.provider)
    return resolve(chosen, model), params


def _given(system: Completer | None) -> Completer:
    if system is None:
        raise NoSystemModelError
    return system


def model_params(model: Model) -> dict[str, float]:
    """The call parameters a model gives: its temperature and its most tokens."""
    if model.params is None:
        return {}
    params: dict[str, float] = {}
    if model.params.temperature is not None:
        params["temperature"] = model.params.temperature
    if model.params.max_tokens is not None:
        params["max_tokens"] = model.params.max_tokens
    return params


def usage_cost(usage: Mapping[str, object]) -> float:
    """What a model call cost, from its usage (``cost_usd``; nothing when it says none)."""
    cost = usage.get("cost_usd")
    return float(cost) if isinstance(cost, int | float) and not isinstance(cost, bool) else 0.0


def routing_tools(flow: Flow, handoffs: Sequence[str], *, can_finish: bool) -> list[ToolSpec]:
    """The handoff tool (to one of ``handoffs``) and the finish tool, those a turn is offered."""
    tools: list[ToolSpec] = []
    if len(handoffs) > 0:
        candidates = "\n".join(f"- {pid}: {describe(flow, pid)}" for pid in handoffs)
        tools.append(
            {
                "name": HANDOFF_TOOL,
                "description": (
                    "Hand the conversation to the participant who should speak next."
                    f" The candidates:\n{candidates}"
                ),
                "parameters": {
                    "type": "object",
                    "properties": {"to": {"type": "string", "enum": list(handoffs)}},
                    "required": ["to"],
                },
            }
        )
    if can_finish:
        tools.append(
            {
                "name": FINISH_TOOL,
                "description": (
                    "End this conversation. Call it when the task is done and nobody else"
                    " needs to speak."
                ),
                "parameters": {"type": "object", "properties": {}},
            }
        )
    return tools


def describe(flow: Flow, pid: str) -> str:
    """Participant ``pid`` as a model is told of it: its description, else its name."""
    part = flow.participants[pid]
    return part.name if part.description is None else part.description


def structured_value(schema: JsonSchema, text: str) -> tuple[JsonValue, list[str]]:
    """The object a structured reply's ``text`` holds, and what is wrong with it, if anything."""
    try:
        value = _read_json(text)
    except ValueError as problem:
        return None, [f"it is not JSON ({problem})"]
    return value, reply_problems(schema, value)


def _read_json(text: str) -> JsonValue:
    """The JSON in a reply: all of it, else the object amid other words or in a code fence."""
    reply = text.strip()
    try:
        return strict_json(reply)
    except ValueError:
        start, end = reply.find("{"), reply.rfind("}")
        if start == -1 or end < start:
            raise
        return strict_json(reply[start : end + 1])


@dataclass(frozen=True)
class _Ask:
    """How one turn asks its model: the provider, what it is offered, its system prompt."""

    completer: Completer
    tools: list[ToolSpec]
    system: str
    params: dict[str, float]
    turn: "_Turn"


@dataclass
class _Turn:
    """One tool-calling turn: what it asked for, which tool each name is, what it called."""

    request: SpeakRequest
    #: The name each of the speaker's own tools is offered under, to its tool id.
    offered: Mapping[str, str]
    calls: list[str] = field(default_factory=list[str])

    def called(self) -> tuple[str, ...]:
        """The tool ids called, each once, in the order first called."""
        return tuple(dict.fromkeys(self.calls))


def _result(call: ToolCall, content: str, *, error: bool = False) -> ToolMessage:
    """The message answering ``call``."""
    message: ToolMessage = {
        "role": "tool",
        "tool_call_id": call.id,
        "name": call.name,
        "content": content,
    }
    if error:
        message["is_error"] = True
    return message


def _ending(call: ToolCall, request: SpeakRequest) -> Reply | str:
    """The handoff or finish a call makes, else why it cannot be acted on (sent back)."""
    if call.name == FINISH_TOOL and request.can_finish:
        return Reply(text="", finish=True)
    if call.name == HANDOFF_TOOL and request.handoffs != ():
        to = call.arguments.get("to")
        if isinstance(to, str) and to in request.handoffs:
            return Reply(text="", handoff=to)
        return f"`to` must be one of: {', '.join(request.handoffs)}"
    return f"there is no tool {call.name!r} here"


__all__ = [
    "DEFAULT_SUMMARY_PROMPT",
    "FINISH_TOOL",
    "HANDOFF_TOOL",
    "MAX_TOOL_ROUNDS",
    "REPLY_AGAIN",
    "REPLY_AS_JSON",
    "REPLY_RETRIES",
    "NativeRuntime",
    "ask_actor",
    "completer_for",
    "describe",
    "model_params",
    "routing_tools",
    "structured_value",
    "usage_cost",
]
