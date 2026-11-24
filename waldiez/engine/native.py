# SPDX-License-Identifier: Apache-2.0
"""The native runtime: turns made by wactorz's own model providers, in-process.

An `llm` participant's turn is one completion: its prompt (rendered) as the
system prompt, and the conversation's transcript rewritten for it by the one
history rule every engine follows (`project`). Model calls go through a
`Completer`, which is what both a wactorz provider and an agent's ``me.llm``
are, so cost and the cost limit come with them.

What the native runtime does not make yet (tools, handoffs, structured
replies, people, functions, other actors) is listed by `unsupported`, so a flow
that needs it is refused before it runs rather than halfway through.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from functools import cached_property
from typing import Literal, Protocol

from waldiez.flow.errors import Problem
from waldiez.flow.model import (
    ByModel,
    ByParticipant,
    Choose,
    Flow,
    LlmParticipant,
    Model,
)
from waldiez.flow.templates import as_text, render

from .runtime import ChooseRequest, Entry, Reply, SpeakRequest, SummaryRequest

#: A chat message as wactorz providers take it.
Message = dict[str, str]
Role = Literal["user", "assistant"]

#: The summary prompt of a ``summary`` result that names none.
DEFAULT_SUMMARY_PROMPT = (
    "Summarize the conversation above: what was decided, and what is left open."
)

#: Appended when the transcript ends on the speaker's own turn, since a
#: completion is asked of the model after a user message.
YOUR_TURN = "(Your turn.)"


class Completer(Protocol):
    """A model provider as wactorz has one: ``LLMProvider`` or an agent's ``me.llm``."""

    async def complete(
        self, messages: list[Message], system: str = "", **kwargs: float
    ) -> tuple[str, Mapping[str, object]]:
        """The model's reply to ``messages`` and the call's usage (with ``cost_usd``)."""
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
    def participant_kind(cls, kind: str) -> "UnsupportedTurnError":
        """The error for a turn of a participant kind other than `llm`."""
        return cls(f"{kind} participants")

    @classmethod
    def participant_choosing(cls) -> "UnsupportedTurnError":
        """The error for a choice made by a coordinator participant."""
        return cls("a participant choosing the speaker")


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
    who said it. Consecutive messages of one role are merged, and a transcript
    ending on ``me``'s own turn gets a closing user message, so it always
    alternates and ends on the user.
    """
    messages: list[Message] = []
    for entry in history:
        role: Role = "assistant" if entry.kind == "turn" and entry.speaker == me else "user"
        if entry.kind == "start" or role == "assistant":
            text = entry.text
        else:
            text = f"{labels.speaker(entry)}: {entry.text}"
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
    for pid, part in flow.participants.items():
        at = f"/participants/{pid}"
        if not isinstance(part, LlmParticipant):
            problems.append(Problem(at, f"{part.kind} participants"))
            continue
        if part.tools != []:
            problems.append(Problem(f"{at}/tools", "tools"))
        if part.handoffs is not None:
            problems.append(Problem(f"{at}/handoffs", "handoffs"))
        if part.response_schema is not None:
            problems.append(Problem(f"{at}/response_schema", "structured replies"))
    for cid, conv in flow.conversations.items():
        for at, tgt in conv.targets():
            if isinstance(tgt, Choose) and isinstance(tgt.by, ByParticipant):
                problems.append(
                    Problem(f"/conversations/{cid}/{at}/by", "a participant choosing the speaker")
                )
    if not other_models:
        problems += [
            Problem(at, f"models other than the system's ({mid}: {model.provider})")
            for at, mid, model in _models_used(flow)
            if model.provider != "system"
        ]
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
    """Makes `llm` turns, model choices and summaries with wactorz providers."""

    flow: Flow
    #: The system's provider: what ``{"provider": "system"}`` means (``me.llm``).
    system: Completer
    #: Providers for the flow's other models; None refuses them.
    resolve: ModelResolver | None = None

    async def speak(self, request: SpeakRequest) -> Reply:
        """One `llm` participant's turn."""
        part = request.participant
        if not isinstance(part, LlmParticipant):
            raise UnsupportedTurnError.participant_kind(part.kind)
        prompt = part.prompt if isinstance(part.prompt, str) else "\n".join(part.prompt)
        system = as_text(render(prompt, request.names))
        messages = project(request.history, request.participant_id, self.labels)
        completer, params = self.model(part.model)
        text, usage = await completer.complete(messages, system, **params)
        return Reply(text=text, cost_usd=_cost(usage))

    async def choose(self, request: ChooseRequest) -> str:
        """A model's pick of the next speaker (the core checks it is a candidate)."""
        by = request.by
        if isinstance(by, ByParticipant):
            raise UnsupportedTurnError.participant_choosing()
        candidates = "\n".join(f"- {pid}: {request.descriptions[pid]}" for pid in request.among)
        instruction = (
            ""
            if request.prompt is None
            else as_text(render(request.prompt, request.names)) + "\n\n"
        )
        system = (
            f"{instruction}You pick who speaks next in this conversation. The candidates:\n"
            f"{candidates}\n\nReply with the id of one candidate and nothing else."
        )
        content = transcript(request.history, self.labels)
        completer, params = self.model(by.model)
        text, _usage = await completer.complete(
            [{"role": "user", "content": content}], system, **params
        )
        return _pick(text, request.among)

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
    "YOUR_TURN",
    "Completer",
    "Labels",
    "Message",
    "ModelResolver",
    "NativeRuntime",
    "UnsupportedModelError",
    "UnsupportedTurnError",
    "project",
    "transcript",
    "unsupported",
]
