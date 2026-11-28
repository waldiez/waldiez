# SPDX-License-Identifier: Apache-2.0
"""The native runtime: turns made by wactorz's own model providers, in-process.

An `llm` participant's turn is one completion: its prompt (rendered) as the
system prompt, and the conversation's transcript rewritten for it by the one
history rule every engine follows (`project`). Model calls go through a
`Completer`, which is what both a wactorz provider and an agent's ``me.llm``
are, so cost and the cost limit come with them.

A participant is offered its own tools (`waldiez.tools`), and, when it may
hand off or finish, two the engine makes: `handoff`, whose ``to`` is one of the
participants it may hand to, and `finish`. Calling either ends its turn. A call
to one of its own tools is answered with the tool's result (or what went wrong,
for the model to read) and the model is asked again. Tool calls stay private to
the speaker: only the turn's text goes into the transcript.

A `function` participant's turn is one call of its tool, with its ``args``
rendered; the result is the turn's value, and as text its message.

A `human` participant's turn is a question to the person (an `Operator`): its
prompt, rendered, with the last message as context, answered by picking one of
its ``options``, or, when it may hand off or finish, one of those (`HAND_OFF_TO`,
`FINISH_OPTION`). wactorz asks with options only, so a human with none to offer
is refused (free-text answers wait for wactorz). An `agent` participant's turn
is a task to that wactorz actor (an `Asker`), ``{"text": <the last message>}``;
its reply is the turn's value, and as text its message. A person who does not
answer in time, or an actor that is missing, fails or does not answer, fails
the conversation with the reason (`TurnFailedError`).

An `llm` participant with a ``response_schema`` is told to reply with one JSON
object matching it (the schema is added to its system prompt). Its reply is
read as JSON (a code fence or words around the object are tolerated) and
checked against the schema; one that does not match is sent back with what is
wrong, up to `REPLY_RETRIES` times, and then fails the conversation
(`TurnFailedError`). The turn's value is the object, and its text the object as
JSON. Ordinary tools are offered as usual; it is the reply after them that is
the object.

A `choose` by a participant asks that participant, by its kind: an `llm` one
picks the way a model does, with its own prompt and model; a `human` one is
asked "who speaks next?" with the candidates' names as the options; a
`function` one's tool is called with its args and returns the id; an `agent`
one's actor is sent the last message and the candidate ids and answers with
one. None of it is a turn: the pick is not in the history. The core checks the
pick is a candidate, whoever made it.

What the native runtime does not make yet (free-text answers) is listed by
`unsupported`, so a flow that needs it is refused before it runs rather than
halfway through.
"""

import json
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import cached_property
from typing import Literal, Protocol, cast

from pydantic import JsonValue

from waldiez.flow.errors import Problem
from waldiez.flow.model import (
    AgentParticipant,
    ByModel,
    ByParticipant,
    Choose,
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
from waldiez.tools import ToolError, Toolset, ToolSpec

from .runtime import ChooseRequest, Entry, Reply, SpeakRequest, SummaryRequest, TurnFailedError

#: A chat message as wactorz providers take it.
Message = dict[str, str]
#: A message of a call with tools: also the model's tool calls and their results.
ToolMessage = dict[str, object]
Role = Literal["user", "assistant"]

#: The engine-made tool that hands the turn to another participant.
HANDOFF_TOOL = "handoff"
#: The engine-made tool that ends the conversation.
FINISH_TOOL = "finish"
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
#: What stands for an empty reply when it is sent back to the model.
NO_REPLY = "(no reply)"

#: The summary prompt of a ``summary`` result that names none.
DEFAULT_SUMMARY_PROMPT = (
    "Summarize the conversation above: what was decided, and what is left open."
)

#: Appended when the transcript ends on the speaker's own turn, since a
#: completion is asked of the model after a user message.
YOUR_TURN = "(Your turn.)"

#: The option a person picks to hand the turn to a participant: ``HAND_OFF_TO.format(name)``.
HAND_OFF_TO = "Hand off to {}"
#: The option a person picks to end the conversation.
FINISH_OPTION = "Finish"
#: What a person choosing the speaker is asked when the `choose` has no prompt,
#: followed by the candidates and their descriptions.
WHO_NEXT = "Who speaks next?"
#: What wactorz shows a person (`wactorz.core.outbound`): at most this many
#: options, each at most `MAX_OPTION_CHARS` long.
MAX_OPTIONS = 10
MAX_OPTION_CHARS = 60


@dataclass(frozen=True)
class Question:
    """What a `human` participant's turn asks the person."""

    text: str
    options: tuple[str, ...]
    #: What they read before answering: the message they are answering.
    context: str
    timeout_s: float | None = None


class Operator(Protocol):
    """Asks the person a question and waits for the option they pick."""

    async def ask(self, question: Question, /) -> str:
        """The option picked (raises ``TimeoutError`` past ``timeout_s``)."""
        ...


#: Sends a wactorz actor a task and waits for its reply: ``me.ask`` with the
#: actor's name, the payload and the timeout (None: wactorz's own).
Asker = Callable[[str, JsonValue, "float | None"], Awaitable[object]]


class ToolCall(Protocol):
    """One tool call in a model's reply (wactorz's ``ToolCall``)."""

    @property
    def id(self) -> str:
        """The call's id, which its result answers."""
        ...

    @property
    def name(self) -> str:
        """The tool called."""
        ...

    @property
    def arguments(self) -> Mapping[str, object]:
        """The arguments the model gave."""
        ...


class ToolCompletion(Protocol):
    """A model's reply when it was offered tools (wactorz's ``ToolCompletion``)."""

    @property
    def content(self) -> str:
        """The reply's text."""
        ...

    @property
    def usage(self) -> Mapping[str, object]:
        """The call's usage, with ``cost_usd``."""
        ...

    @property
    def tool_calls(self) -> Sequence[ToolCall]:
        """The tools the model called, in order."""
        ...

    @property
    def assistant_message(self) -> Mapping[str, object] | None:
        """The reply as the provider wants it back before the calls' results."""
        ...


class Completer(Protocol):
    """A model provider as wactorz has one: ``LLMProvider`` or an agent's ``me.llm``."""

    async def complete(
        self, messages: list[Message], system: str = "", **kwargs: float
    ) -> tuple[str, Mapping[str, object]]:
        """The model's reply to ``messages`` and the call's usage (with ``cost_usd``)."""
        ...

    async def complete_with_tools(
        self,
        messages: list[ToolMessage],
        tools: list[ToolSpec],
        system: str = "",
        **kwargs: float,
    ) -> ToolCompletion:
        """The model's reply to ``messages`` with ``tools`` offered."""
        ...


#: Finds the provider for a flow's model that is not the system's
#: (wactorz#309); given the model's id and its definition.
ModelResolver = Callable[[str, Model], Completer]


class UnsupportedModelError(ValueError):
    """A model this runtime has no provider for."""

    def __init__(self, model_id: str, provider: str) -> None:
        """The error for model ``model_id`` of ``provider``."""
        super().__init__(
            f"model {model_id!r} ({provider}) needs a provider other than the system's,"
            " and this runtime was given no way to make one"
        )


class UnsupportedTurnError(ValueError):
    """A turn of a kind the native runtime does not make yet."""

    def __init__(self, what: str) -> None:
        """The error for ``what`` the runtime cannot do."""
        super().__init__(f"the native runtime does not support {what} yet")

    @classmethod
    def missing_tool(cls, tid: str) -> "UnsupportedTurnError":
        """The error for a tool the runtime was not given."""
        return cls(f"a turn with tool {tid!r}, which this runtime was not given")

    @classmethod
    def no_operator(cls) -> "UnsupportedTurnError":
        """The error for a `human` turn on a runtime given no operator."""
        return cls("human participants without a way to ask a person (it was given none)")

    @classmethod
    def no_asker(cls) -> "UnsupportedTurnError":
        """The error for an `agent` turn on a runtime given no way to ask actors."""
        return cls("agent participants without a way to ask another actor (it was given none)")


@dataclass(frozen=True)
class Labels:
    """How a transcript names who said what: participants and conversations apart."""

    participants: Mapping[str, str]
    conversations: Mapping[str, str]

    @classmethod
    def of(cls, flow: Flow) -> "Labels":
        """Each participant's ``name``, and each conversation's (its id when unnamed)."""
        return cls(
            participants={pid: p.name for pid, p in flow.participants.items()},
            conversations={
                cid: cid if c.name is None else c.name for cid, c in flow.conversations.items()
            },
        )

    def speaker(self, entry: Entry) -> str:
        """Who an entry is from: a participant for a turn, a conversation for a result."""
        names = self.conversations if entry.kind == "result" else self.participants
        return names.get(entry.speaker, entry.speaker)


def project(history: tuple[Entry, ...], me: str, labels: Labels) -> list[Message]:
    """The transcript as participant ``me`` sees it.

    Its own turns are ``assistant``; everything else (the opening message,
    other participants, a sub-conversation's result) is ``user``, prefixed with
    who said it. An entry with no words (a turn that only handed off or
    finished) is `NO_REPLY`, since providers refuse an empty message.
    Consecutive messages of one role are merged, and a transcript ending on
    ``me``'s own turn gets a closing user message, so it always alternates and
    ends on the user.
    """
    messages: list[Message] = []
    for entry in history:
        role: Role = "assistant" if entry.kind == "turn" and entry.speaker == me else "user"
        said = entry.text if entry.text.strip() != "" else NO_REPLY
        if entry.kind == "start" or role == "assistant":
            text = said
        else:
            text = f"{labels.speaker(entry)}: {said}"
        if messages != [] and messages[-1]["role"] == role:
            messages[-1]["content"] += f"\n\n{text}"
        else:
            messages.append({"role": role, "content": text})
    if messages == [] or messages[-1]["role"] == "assistant":
        messages.append({"role": "user", "content": YOUR_TURN})
    return messages


def transcript(history: tuple[Entry, ...], labels: Labels) -> str:
    """The whole conversation as one text, as an observer reads it."""
    lines = [e.text if e.kind == "start" else f"{labels.speaker(e)}: {e.text}" for e in history]
    return "\n\n".join(lines)


def unsupported(flow: Flow, *, other_models: bool = False) -> list[Problem]:
    """What in ``flow`` the native runtime cannot run yet, where it is.

    ``other_models`` says whether the runtime will be given a `ModelResolver`;
    without one, every model a flow uses other than the system's is listed.
    """
    problems: list[Problem] = []
    speaking = {pid for conv in flow.conversations.values() for pid in conv.participants}
    for pid, part in flow.participants.items():
        if isinstance(part, HumanParticipant) and pid in speaking:
            problems += _option_problems(flow, f"/participants/{pid}", part)
    for cid, conv in flow.conversations.items():
        for at, tgt in conv.targets():
            if not isinstance(tgt, Choose) or not isinstance(tgt.by, ByParticipant):
                continue
            if isinstance(flow.participants.get(tgt.by.participant), HumanParticipant):
                names = [flow.participants[p].name for p in tgt.among]
                problems += _offer_problems(f"/conversations/{cid}/{at}/by", names)
    if not other_models:
        problems += [
            Problem(at, f"models other than the system's ({mid}: {model.provider})")
            for at, mid, model in _models_used(flow)
            if model.provider != "system"
        ]
    return problems


def human_options(flow: Flow, part: HumanParticipant) -> tuple[str, ...]:
    """Every option a person is offered at a turn of ``part``, wherever it may hand off.

    Its own ``options``, then one per participant it may hand off to and the
    finish, when it may (a turn offers those of them in its conversation).
    """
    handoffs = part.handoffs
    ends: list[str] = []
    if handoffs is not None:
        ends += [HAND_OFF_TO.format(flow.participants[p].name) for p in handoffs.to]
        if handoffs.finish:
            ends.append(FINISH_OPTION)
    return (*(o.strip() for o in ([] if part.options is None else part.options)), *ends)


def _option_problems(flow: Flow, at: str, part: HumanParticipant) -> list[Problem]:
    options = human_options(flow, part)
    if options == ():
        return [Problem(at, "a person answering in their own words (give it options)")]
    return _offer_problems(at, options)


def _offer_problems(at: str, options: Sequence[str]) -> list[Problem]:
    """What wactorz cannot show a person among ``options``: too many, too long, twice."""
    problems: list[Problem] = []
    if len(options) > MAX_OPTIONS:
        problems.append(
            Problem(at, f"more than {MAX_OPTIONS} options for a person, with its handoffs")
        )
    seen: set[str] = set()
    for option in options:
        if option == "" or len(option) > MAX_OPTION_CHARS:
            problems.append(Problem(at, f"option {option!r} (1 to {MAX_OPTION_CHARS} characters)"))
        elif option.casefold() in seen:
            problems.append(Problem(at, f"option {option!r} offered twice"))
        seen.add(option.casefold())
    return problems


def _models_used(flow: Flow) -> list[tuple[str, str, Model]]:
    """Every model a run can call, with where it is named (or implied, as the default)."""
    refs: list[tuple[str, str | None]] = [
        (f"/participants/{pid}", p.model)
        for pid, p in flow.participants.items()
        if isinstance(p, LlmParticipant)
    ]
    for cid, conv in flow.conversations.items():
        refs += [
            (f"/conversations/{cid}/{at}/by", tgt.by.model)
            for at, tgt in conv.targets()
            if isinstance(tgt, Choose) and isinstance(tgt.by, ByModel)
        ]
        if conv.result.summary is not None:
            refs.append((f"/conversations/{cid}/result/summary", conv.result.summary.model))
    used: list[tuple[str, str, Model]] = []
    for at, ref in refs:
        found = flow.model_for(ref)
        if found is not None:
            used.append((at, found[0], found[1]))
    return used


@dataclass
class NativeRuntime:
    """Makes turns, model choices and summaries with wactorz providers, people and actors."""

    flow: Flow
    #: The system's provider: what ``{"provider": "system"}`` means (``me.llm``).
    system: Completer
    #: Providers for the flow's other models; None refuses them.
    resolve: ModelResolver | None = None
    #: The flow's tools by id, made by `waldiez.tools.resolve`.
    tools: Mapping[str, Toolset] = field(default_factory=dict[str, Toolset])
    #: Asks the person a `human` participant's question; None refuses such turns.
    operator: Operator | None = None
    #: Asks an `agent` participant's actor; None refuses such turns.
    asker: Asker | None = None

    async def speak(self, request: SpeakRequest) -> Reply:
        """One participant's turn."""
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
        messages = project(request.history, request.participant_id, self.labels)
        if schema is None:
            return await self._reply(ask, messages)
        return await self._structured(part.name, schema, ask, messages)

    async def _structured(
        self, who: str, schema: JsonSchema, ask: "_Ask", messages: list[Message]
    ) -> Reply:
        """A reply that is an object matching ``schema``, asked again while it is not."""
        cost = 0.0
        retries = 0
        while True:
            reply = await self._reply(ask, messages)
            cost += reply.cost_usd
            value, problems = _structured_value(schema, reply.text)
            if problems == []:
                text = json.dumps(value, ensure_ascii=False)
                return Reply(text=text, value=value, tools=ask.turn.called(), cost_usd=cost)
            if retries == REPLY_RETRIES:
                raise TurnFailedError(mismatch(who, problems))
            retries += 1
            again = REPLY_AGAIN.format("; ".join(problems[:NAMED_PROBLEMS]))
            said = reply.text.strip()
            messages = [
                *messages,
                {"role": "assistant", "content": said if said != "" else NO_REPLY},
                {"role": "user", "content": again},
            ]

    async def _reply(self, ask: "_Ask", messages: list[Message]) -> Reply:
        """The model's reply to ``messages``: one completion, or a tool-calling turn."""
        if ask.tools == []:
            text, usage = await ask.completer.complete(messages, ask.system, **ask.params)
            return Reply(text=text, cost_usd=_cost(usage))
        return await self._with_tools(ask, [dict(m) for m in messages])

    async def _function(self, part: FunctionParticipant, request: SpeakRequest) -> Reply:
        """A `function` participant's turn: its tool, called once with its rendered args."""
        value = await self._call_function(part, request.names)
        return Reply(text=as_text(value), value=value, tools=(part.tool,))

    async def _call_function(self, part: FunctionParticipant, names: Names) -> JsonValue:
        """A `function` participant's tool, called once with its args rendered on ``names``."""
        toolset = self._toolset(part.tool)
        args = render_object(part.call_args, names)
        return await toolset.call(str(toolset.specs[0]["name"]), args)

    async def _human(self, part: HumanParticipant, request: SpeakRequest) -> Reply:
        """A `human` participant's turn: a question, answered with an option."""
        if self.operator is None:
            raise UnsupportedTurnError.no_operator()
        names = {pid: self.flow.participants[pid].name for pid in request.handoffs}
        ends = {HAND_OFF_TO.format(names[pid]): pid for pid in request.handoffs}
        own = tuple(o.strip() for o in ([] if part.options is None else part.options))
        options = (*own, *ends, *([FINISH_OPTION] if request.can_finish else []))
        text = (
            f"Your turn as {part.name}."
            if part.prompt is None
            else as_text(render(part.prompt, request.names))
        )
        question = Question(text, options, self._said_last(request.history), part.timeout_s)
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
        value = await self._ask_actor(part, {"text": _last_text(request.history)})
        return Reply(text=as_text(value), value=value)

    async def _ask_actor(self, part: AgentParticipant, payload: JsonValue) -> JsonValue:
        """``payload`` sent to an `agent` participant's actor; its reply, as JSON."""
        if self.asker is None:
            raise UnsupportedTurnError.no_asker()
        try:
            got = await self.asker(part.actor, payload, part.timeout_s)
        except TimeoutError:
            raise TurnFailedError.actor_silent(part.name, part.actor) from None
        except (LookupError, RuntimeError) as problem:  # missing, not taking tasks, or failed
            raise TurnFailedError.actor_failed(part.name, part.actor, problem) from None
        return _json(got)

    def _said_last(self, history: tuple[Entry, ...]) -> str:
        """The last message, as a person reads it: who said it, then what."""
        if history == ():
            return ""
        entry = history[-1]
        return (
            entry.text if entry.kind == "start" else f"{self.labels.speaker(entry)}: {entry.text}"
        )

    def _own_tools(self, part: LlmParticipant) -> dict[str, Toolset]:
        return {tid: self._toolset(tid) for tid in part.tools}

    def _toolset(self, tid: str) -> Toolset:
        toolset = self.tools.get(tid)
        if toolset is None:
            raise UnsupportedTurnError.missing_tool(tid)
        return toolset

    def engine_tools(self, request: SpeakRequest) -> list[ToolSpec]:
        """The handoff and finish tools a turn is offered, if any."""
        tools: list[ToolSpec] = []
        if request.handoffs != ():
            candidates = "\n".join(f"- {pid}: {self._describe(pid)}" for pid in request.handoffs)
            tools.append(
                {
                    "name": HANDOFF_TOOL,
                    "description": (
                        "Hand the conversation to the participant who should speak next."
                        f" The candidates:\n{candidates}"
                    ),
                    "parameters": {
                        "type": "object",
                        "properties": {"to": {"type": "string", "enum": list(request.handoffs)}},
                        "required": ["to"],
                    },
                }
            )
        if request.can_finish:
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

    async def _with_tools(self, ask: "_Ask", messages: list[ToolMessage]) -> Reply:
        """A turn whose model is offered tools: answered until it stops calling them."""
        turn = ask.turn
        cost = 0.0
        text = ""
        for _ in range(MAX_TOOL_ROUNDS):
            reply = await ask.completer.complete_with_tools(
                messages, ask.tools, ask.system, **ask.params
            )
            cost += _cost(reply.usage)
            text = reply.content
            if len(reply.tool_calls) == 0:
                break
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
        return Reply(text=text, cost_usd=cost, tools=turn.called())

    def _describe(self, pid: str) -> str:
        part = self.flow.participants[pid]
        return part.name if part.description is None else part.description

    async def choose(self, request: ChooseRequest) -> str:
        """The next speaker, picked by a model or a participant (the core checks the pick)."""
        by = request.by
        if isinstance(by, ByModel):
            return await self._model_pick(by.model, [], request)
        part = self.flow.participants[by.participant]
        if isinstance(part, LlmParticipant):
            prompt = part.prompt if isinstance(part.prompt, str) else "\n".join(part.prompt)
            return await self._model_pick(part.model, [prompt], request)
        if isinstance(part, HumanParticipant):
            return await self._person_pick(part, request)
        if isinstance(part, FunctionParticipant):
            return as_text(await self._call_function(part, request.names)).strip()
        payload: JsonValue = {"text": _last_text(request.history), "among": list(request.among)}
        return as_text(await self._ask_actor(part, payload)).strip()

    async def _model_pick(
        self, model_id: str | None, prompts: list[str], request: ChooseRequest
    ) -> str:
        """A model's pick: ``prompts`` (rendered), the choice's own, then the candidates."""
        own: list[str] = [] if request.prompt is None else [request.prompt]
        instructions = [as_text(render(p, request.names)) for p in [*prompts, *own]]
        system = "".join(f"{text}\n\n" for text in instructions) + (
            "You pick who speaks next in this conversation. The candidates:\n"
            f"{self._candidates(request)}\n\nReply with the id of one candidate and nothing else."
        )
        content = transcript(request.history, self.labels)
        completer, params = self.model(model_id)
        text, _usage = await completer.complete(
            [{"role": "user", "content": content}], system, **params
        )
        return _pick(text, request.among)

    async def _person_pick(self, part: HumanParticipant, request: ChooseRequest) -> str:
        """A person's pick, among the candidates' names (an unknown answer is passed on)."""
        if self.operator is None:
            raise UnsupportedTurnError.no_operator()
        ids = {self.labels.participants[pid]: pid for pid in request.among}
        asked = (
            WHO_NEXT if request.prompt is None else as_text(render(request.prompt, request.names))
        )
        text = f"{asked}\n\n{self._candidates(request, by_name=True)}"
        context = self._said_last(request.history)
        question = Question(text, tuple(ids), context, part.timeout_s)
        try:
            answer = (await self.operator.ask(question)).strip()
        except TimeoutError:
            raise TurnFailedError.no_answer(part.name, part.timeout_s) from None
        return ids.get(answer, answer)

    def _candidates(self, request: ChooseRequest, *, by_name: bool = False) -> str:
        """One line per candidate, by its id (or its name, for a person): its description."""
        lines = [
            f"- {self.labels.participants[pid] if by_name else pid}: {request.descriptions[pid]}"
            for pid in request.among
        ]
        return "\n".join(lines)

    async def summarize(self, request: SummaryRequest) -> str:
        """A conversation's result, written by a model from its transcript."""
        summary = request.summary
        prompt = DEFAULT_SUMMARY_PROMPT if summary.prompt is None else summary.prompt
        system = as_text(render(prompt, request.names))
        content = transcript(request.history, self.labels)
        completer, params = self.model(summary.model)
        text, _usage = await completer.complete(
            [{"role": "user", "content": content}], system, **params
        )
        return text

    def model(self, model_id: str | None) -> tuple[Completer, dict[str, float]]:
        """The provider and call parameters for a model id (None: the flow's default)."""
        found = self.flow.model_for(model_id)
        if found is None:  # no such model, and no `default`: the system's
            return self.system, {}
        chosen, model = found
        params = _params(model)
        if model.provider == "system":
            return self.system, params
        if self.resolve is None:
            raise UnsupportedModelError(chosen, model.provider)
        return self.resolve(chosen, model), params

    @cached_property
    def labels(self) -> Labels:
        """How this flow's transcripts name participants and conversations."""
        return Labels.of(self.flow)


def _last_text(history: tuple[Entry, ...]) -> str:
    """The text of the last message, or nothing before the first."""
    return history[-1].text if history != () else ""


def _json(value: object) -> JsonValue:
    """An actor's reply as JSON: as it is when it is JSON, else its text."""
    try:
        return cast("JsonValue", json.loads(json.dumps(value)))
    except (TypeError, ValueError):
        return str(value)


def _params(model: Model) -> dict[str, float]:
    if model.params is None:
        return {}
    params: dict[str, float] = {}
    if model.params.temperature is not None:
        params["temperature"] = model.params.temperature
    if model.params.max_tokens is not None:
        params["max_tokens"] = model.params.max_tokens
    return params


def _cost(usage: Mapping[str, object]) -> float:
    cost = usage.get("cost_usd")
    return float(cost) if isinstance(cost, int | float) and not isinstance(cost, bool) else 0.0


def _structured_value(schema: JsonSchema, text: str) -> tuple[JsonValue, list[str]]:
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


def _pick(text: str, among: tuple[str, ...]) -> str:
    """The candidate a model named: its whole reply, else the first id it mentions."""
    reply = text.strip().strip("`'\".").strip()
    if reply in among:
        return reply
    words = {w.strip("`'\".,:;()") for w in reply.split()}
    for pid in among:
        if pid in words:
            return pid
    return reply


__all__ = [
    "DEFAULT_SUMMARY_PROMPT",
    "FINISH_OPTION",
    "FINISH_TOOL",
    "HANDOFF_TOOL",
    "HAND_OFF_TO",
    "MAX_OPTIONS",
    "MAX_OPTION_CHARS",
    "MAX_TOOL_ROUNDS",
    "NO_REPLY",
    "REPLY_AGAIN",
    "REPLY_AS_JSON",
    "REPLY_RETRIES",
    "WHO_NEXT",
    "YOUR_TURN",
    "Asker",
    "Completer",
    "Labels",
    "Message",
    "ModelResolver",
    "NativeRuntime",
    "Operator",
    "Question",
    "ToolCall",
    "ToolCompletion",
    "ToolMessage",
    "ToolSpec",
    "UnsupportedModelError",
    "UnsupportedTurnError",
    "human_options",
    "project",
    "transcript",
    "unsupported",
]
