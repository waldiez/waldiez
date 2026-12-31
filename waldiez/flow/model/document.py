# SPDX-License-Identifier: Apache-2.0
"""Conversations, the wactorz binding, and the file itself."""

from __future__ import annotations

from typing import Literal, cast

from pydantic import (
    Field,
    JsonValue,
    model_validator,
)

from waldiez.flow.schedules import Schedule

from .base import (
    AgentName,
    Avatar,
    Closed,
    ContextKey,
    Id,
    JsonObject,
    JsonSchema,
    MissingFieldError,
    NonEmpty,
    Outcome,
    PackageRequirement,
    Strict,
)
from .parts import (
    LlmParticipant,
    Model,
    Participant,
    Tool,
)
from .routing import (
    ByModel,
    Choose,
    Routing,
    Target,
    ToConversation,
)

# ── conversations ─────────────────────────────────────────────────────────────


class Start(Closed):
    """Who speaks first, to what message."""

    speaker: str
    message: str


class Summary(Closed):
    """How a summary result is made."""

    model: str | None = None
    prompt: str | None = None


class Result(Closed):
    """What a conversation yields: the last turn, a participant's last turn, or a summary."""

    source: Literal["last", "participant", "summary"] = Field(alias="from")
    participant: str | None = None
    summary: Summary | None = None

    @model_validator(mode="after")
    def _what_it_needs(self) -> Result:
        named = {"participant": self.participant, "summary": self.summary}
        if self.source != "last" and named[self.source] is None:
            raise MissingFieldError.for_result(self.source)
        return self


#: The turn cap of a conversation that names none: an unbounded loop of model
#: calls ends only when the money does.
DEFAULT_MAX_TURNS = 10


class Conversation(Strict):
    """Participants taking turns under routing rules, until something ends it."""

    name: str | None = None
    description: str | None = None
    participants: list[Id] = Field(min_length=1)
    start: Start
    routing: Routing = Field(default_factory=Routing)
    max_turns: int | None = Field(default=None, ge=1)
    #: How it ends when it has taken its most turns.
    max_turns_outcome: Outcome = "success"
    timeout_s: float | None = Field(default=None, gt=0)
    context: dict[ContextKey, JsonValue] = Field(default_factory=dict)
    result: Result = Field(default_factory=lambda: Result.model_validate({"from": "last"}))

    @property
    def turn_cap(self) -> int:
        """The most turns it takes: its ``max_turns``, or `DEFAULT_MAX_TURNS`."""
        return DEFAULT_MAX_TURNS if self.max_turns is None else self.max_turns

    def targets(self) -> list[tuple[str, Target]]:
        """Every target in the routing, nested ``return_to`` ones included, by pointer.

        Pointers are relative to the conversation (``routing/default/return_to``).
        The one walk of a conversation's targets, so the checks and every engine
        see the same set.
        """
        pending: list[tuple[str, Target]] = [
            (f"routing/transitions/{i}/then", tr.then)
            for i, tr in enumerate(self.routing.transitions)
        ]
        if self.routing.default is not None:
            pending.append(("routing/default", self.routing.default))
        found: list[tuple[str, Target]] = []
        while pending != []:
            at, tgt = pending.pop(0)
            found.append((at, tgt))
            if isinstance(tgt, ToConversation) and tgt.return_to is not None:
                pending.append((f"{at}/return_to", tgt.return_to))
        return found


# ── the wactorz binding ───────────────────────────────────────────────────────


class Requires(Closed):
    """What the flow agent needs from the machine it runs on."""

    packages: list[PackageRequirement] = Field(default_factory=list)
    ram_mb: int | None = Field(default=None, ge=1)


class Agent(Strict):
    """How the flow runs as one wactorz agent."""

    name: AgentName
    description: str | None = None
    subscribes: NonEmpty | list[NonEmpty] | None = None
    publishes: NonEmpty | None = None
    schedule: Schedule | None = None
    schedule_input: JsonObject | None = None
    input_schema: JsonSchema | None = None
    output_schema: JsonSchema | None = None
    concurrency: int = Field(default=1, ge=1)
    #: The most turns one run takes, in all its conversations; None: no cap of its own.
    max_run_turns: int | None = Field(default=None, ge=1)
    requires: Requires | None = None
    entry: str
    then: list[str] = Field(default_factory=list)
    output: JsonObject | None = None
    avatar: Avatar | None = None

    @property
    def sequence(self) -> list[str]:
        """The conversations a run goes through, in order: `entry`, then `then`."""
        return [self.entry, *self.then]

    @property
    def output_template(self) -> JsonObject:
        """What a run publishes, with the format's default when none is given."""
        return self.output if self.output is not None else {"result": "{result}"}


# ── the file ──────────────────────────────────────────────────────────────────


class Flow(Strict):
    """A `.waldiez` file, schema 1."""

    schema_: Literal[1] = Field(alias="schema")
    version: str | None = None
    id: Id
    name: str = Field(min_length=1)
    description: str | None = None
    tags: list[str] = Field(default_factory=list)
    created_at: str | None = Field(default=None, alias="createdAt")
    updated_at: str | None = Field(default=None, alias="updatedAt")
    engine: Literal["wactorz", "ag2", "langgraph"] | None = None
    models: dict[Id, Model] = Field(default_factory=dict)
    tools: dict[Id, Tool] = Field(default_factory=dict)
    participants: dict[Id, Participant] = Field(min_length=1)
    conversations: dict[Id, Conversation] = Field(min_length=1)
    agent: Agent
    #: Editor-only; `build()` ignores it. Kept as plain data, never interpreted here.
    ui: JsonObject | None = None

    def model_for(self, model_id: str | None) -> tuple[str, Model] | None:
        """The model a reference means: an id, or None for the flow's default.

        A participant, choice or summary that names no model uses the model
        with id ``default`` when the flow defines one, and the system's model
        (``{"provider": "system"}``) when it does not, which is None here.
        """
        chosen = "default" if model_id is None else model_id
        model = self.models.get(chosen)
        return None if model is None else (chosen, model)

    def model_refs(self) -> list[tuple[str, str | None]]:
        """Every model reference a run can follow, by pointer (None: the default).

        The one walk of the models a flow calls, so the engines and the data
        path's refusals see the same set; `model_for` says what each means.
        """
        refs: list[tuple[str, str | None]] = [
            (f"/participants/{pid}", p.model)
            for pid, p in self.participants.items()
            if isinstance(p, LlmParticipant)
        ]
        for cid, conv in self.conversations.items():
            refs += [
                (f"/conversations/{cid}/{at}/by", tgt.by.model)
                for at, tgt in conv.targets()
                if isinstance(tgt, Choose) and isinstance(tgt.by, ByModel)
            ]
            if conv.result.summary is not None:
                refs.append((f"/conversations/{cid}/result/summary", conv.result.summary.model))
        return refs

    def schemas(self) -> list[tuple[str, JsonSchema]]:
        """Every JSON Schema the flow carries, by pointer.

        The one walk of a flow's schemas, so the checks and the data path's
        refusals see the same set.
        """
        found: list[tuple[str, JsonSchema | None]] = [
            ("/agent/input_schema", self.agent.input_schema),
            ("/agent/output_schema", self.agent.output_schema),
        ]
        for pid, part in self.participants.items():
            if isinstance(part, LlmParticipant):
                found.append((f"/participants/{pid}/response_schema", part.response_schema))
        return [(at, schema) for at, schema in found if schema is not None]

    def to_json(self) -> JsonObject:
        """The flow as the JSON a `.waldiez` file holds, defaults left out."""
        return cast("JsonObject", self.model_dump(mode="json", by_alias=True, exclude_unset=True))


for _model in (Conversation, Flow):
    _ = _model.model_rebuild()


__all__ = [
    "DEFAULT_MAX_TURNS",
    "Agent",
    "Conversation",
    "Flow",
    "Requires",
    "Result",
    "Start",
    "Summary",
]
