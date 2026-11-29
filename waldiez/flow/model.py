# SPDX-License-Identifier: Apache-2.0
"""The flow format, schema 1, as typed Python objects.

`flow-1.json` (the JSON Schema beside this module) is the format's definition;
these models are its Python reading and are kept equal to it by the tests,
which run every fixture through both. The loader checks a file against the
JSON Schema first, so these models are what a valid file turns into rather
than a second gate.

Every object may carry `x-<name>` keys for engine-specific settings; they are
kept in ``model_extra`` and any other unknown key is refused.
"""

from __future__ import annotations

from typing import Annotated, ClassVar, Literal, cast

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    JsonValue,
    StringConstraints,
    model_validator,
)

from .schedules import Schedule

ProviderName = Literal["system", "anthropic", "openai", "gemini", "nim", "ollama"]
Outcome = Literal["success", "failure"]
#: A JSON object: what the format holds wherever its content is free.
JsonObject = dict[str, JsonValue]
JsonSchema = JsonObject

# The patterns below are the JSON Schema's own (`$defs` of flow-1.json).
#: The id of a model, tool, participant, conversation or transition.
Id = Annotated[str, StringConstraints(pattern=r"^[A-Za-z][A-Za-z0-9_-]{0,63}$")]
#: A top-level context key: no dots, so a dotted path reads into its value.
ContextKey = Annotated[str, StringConstraints(pattern=r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")]
#: A key, then fields of its value: ``ticket.category``.
ContextPath = Annotated[
    str, StringConstraints(pattern=r"^[A-Za-z_][A-Za-z0-9_]{0,63}(\.[A-Za-z0-9_-]+)*$")
]
#: The wactorz agent's name.
AgentName = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9-]{0,62}$")]
ModuleRef = Annotated[
    str, StringConstraints(pattern=r"^[A-Za-z_][A-Za-z0-9_.]*:[A-Za-z_][A-Za-z0-9_]*$")
]
AvatarPart = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z_]{0,15}$")]


def _whole_number(value: object) -> object:
    """A float that is a whole number as an int: JSON Schema's integer reads ``3.0`` as 3."""
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


class NotAnObjectSchemaError(ValueError):
    """A ``response_schema`` that does not describe an object."""

    def __init__(self) -> None:
        """The error saying what a structured reply's schema must be."""
        super().__init__('a response_schema describes an object: its "type" is "object"')


def _object_schema(schema: JsonSchema) -> JsonSchema:
    if schema.get("type") != "object":
        raise NotAnObjectSchemaError
    return schema


#: The JSON Schema a structured reply matches: always one describing an object,
#: so its fields can be read and routed on.
ResponseSchema = Annotated[JsonSchema, AfterValidator(_object_schema)]

AvatarValue = (
    Annotated[str, StringConstraints(max_length=32, pattern=r"^[#A-Za-z0-9_-]*$")]
    | Annotated[int, BeforeValidator(_whole_number), Field(ge=0, le=9, strict=True)]
)
#: A wactorz avatar (`wactorz.core.avatars`): part name to a short word, a
#: `#colour` or a small number.
Avatar = Annotated[dict[AvatarPart, AvatarValue], Field(max_length=12)]


class UnknownKeyError(ValueError):
    """A key that is neither part of the format nor an `x-` extension."""

    def __init__(self, keys: list[str]) -> None:
        """The error naming the unknown ``keys``."""
        super().__init__(f"unknown keys (only x-<name> extensions may be added): {keys}")


class MissingFieldError(ValueError):
    """A field another field's value makes necessary."""

    def __init__(self, name: str, because: str) -> None:
        """The error for field ``name``, needed ``because`` of another field's value."""
        super().__init__(f"{name!r} is required with {because}")

    @classmethod
    def for_result(cls, source: Literal["participant", "summary"]) -> MissingFieldError:
        """The error for a result ``from`` this source without the field that names it."""
        return cls(source, f"from: {source}")


class Strict(BaseModel):
    """A format object: known keys, plus `x-<name>` extensions and nothing else."""

    model_config: ClassVar[ConfigDict] = ConfigDict(
        extra="allow", populate_by_name=True, protected_namespaces=()
    )

    @model_validator(mode="after")
    def _only_extensions(self) -> Strict:
        extra = self.extensions
        unknown = sorted(k for k in extra if not k.startswith("x-"))
        if unknown != []:
            raise UnknownKeyError(unknown)
        return self

    @property
    def extensions(self) -> JsonObject:
        """The object's `x-<name>` keys."""
        # Always a dict with extra="allow"; None only types the other configs.
        extra = self.model_extra if self.model_extra is not None else dict[str, JsonValue]()
        return dict(extra)


class Closed(BaseModel):
    """A format object that takes no extensions (conditions, targets, small parts)."""

    model_config: ClassVar[ConfigDict] = ConfigDict(
        extra="forbid", populate_by_name=True, protected_namespaces=()
    )


# ── models and tools ──────────────────────────────────────────────────────────


class ModelParams(Closed):
    """Sampling parameters. Closed: a key from data never reaches a provider unchecked."""

    temperature: float | None = Field(default=None, ge=0)
    max_tokens: int | None = Field(default=None, ge=1)


class Model(Strict):
    """A model a participant talks to. `system` is whatever wactorz runs on."""

    provider: ProviderName
    model: str | None = None
    params: ModelParams | None = None


class RegisteredTool(Strict):
    """A tool registered with waldiez under `name` (entry-point group `waldiez.tools`)."""

    kind: Literal["registered"]
    name: str
    description: str | None = None


class ModuleTool(Strict):
    """A function by `module:function` reference. Export only."""

    kind: Literal["module"]
    ref: ModuleRef
    description: str | None = None
    requires: list[str] = Field(default_factory=list)


class McpTool(Strict):
    """Tools from an MCP server: by `url`, by registered `server` name, or started by `command`."""

    kind: Literal["mcp"]
    description: str | None = None
    url: str | None = None
    server: str | None = None
    command: list[str] | None = None
    env: list[str] = Field(default_factory=list)
    include: list[str] | None = None


Tool = Annotated[RegisteredTool | ModuleTool | McpTool, Field(discriminator="kind")]


# ── participants ──────────────────────────────────────────────────────────────


class Handoffs(Closed):
    """Which participants this one may hand the turn to, and whether it may finish."""

    to: list[Id] = Field(default_factory=list)
    finish: bool = False


class LlmParticipant(Strict):
    """A model with a prompt, tools and optionally a structured reply."""

    kind: Literal["llm"]
    name: str
    description: str | None = None
    prompt: str | list[str]
    model: str | None = None
    tools: list[str] = Field(default_factory=list)
    response_schema: ResponseSchema | None = None
    handoffs: Handoffs | None = None
    writes: ContextKey | None = None


class HumanParticipant(Strict):
    """A person, asked through the operator (the dashboard or the CLI)."""

    kind: Literal["human"]
    name: str
    description: str | None = None
    via: Literal["operator"] = "operator"
    prompt: str | None = None
    options: list[str] | None = None
    timeout_s: float | None = Field(default=None, gt=0)
    handoffs: Handoffs | None = None
    writes: ContextKey | None = None


class FunctionParticipant(Strict):
    """A deterministic step: a tool called with templated arguments, no model."""

    kind: Literal["function"]
    name: str
    description: str | None = None
    tool: str
    args: JsonObject | None = None
    writes: ContextKey | None = None

    @property
    def call_args(self) -> JsonObject:
        """The arguments, with the format's default when none are given."""
        return self.args if self.args is not None else {"text": "{last.text}"}


class AgentParticipant(Strict):
    """An existing wactorz actor, reached with `ask`."""

    kind: Literal["agent"]
    name: str
    description: str | None = None
    actor: str
    timeout_s: float | None = Field(default=None, gt=0)
    writes: ContextKey | None = None


Participant = Annotated[
    LlmParticipant | HumanParticipant | FunctionParticipant | AgentParticipant,
    Field(discriminator="kind"),
]


# ── routing: conditions ───────────────────────────────────────────────────────


class Always(Closed):
    """Always holds."""

    kind: Literal["always"]


class From(Closed):
    """The turn that just ended was this participant's."""

    kind: Literal["from"]
    participant: str


class ToolCalled(Closed):
    """The turn that just ended called this tool."""

    kind: Literal["tool_called"]
    tool: str


class ContextEquals(Closed):
    """The value at this dotted path in the conversation's context equals `value`."""

    kind: Literal["context_equals"]
    key: ContextPath
    value: JsonValue


class TextContains(Closed):
    """The turn that just ended says this text."""

    kind: Literal["text_contains"]
    text: str = Field(min_length=1)
    case_sensitive: bool = False


class AllAny(Closed):
    """Every (`all`) or some (`any`) of the conditions hold."""

    kind: Literal["all", "any"]
    of: list[Condition] = Field(min_length=1)


class Not(Closed):
    """The condition does not hold."""

    kind: Literal["not"]
    condition: Condition


Condition = Annotated[
    Always | From | ToolCalled | ContextEquals | TextContains | AllAny | Not,
    Field(discriminator="kind"),
]


# ── routing: targets ──────────────────────────────────────────────────────────


class ToParticipant(Closed):
    """This participant speaks next."""

    kind: Literal["participant"]
    participant: str


class Relative(Closed):
    """The next in turn order, the same speaker again, or the conversation's first speaker."""

    kind: Literal["round_robin", "stay", "initiator"]


class Terminate(Closed):
    """The conversation ends. A `failure` stops an `agent.then` sequence."""

    kind: Literal["terminate"]
    reason: str | None = None
    outcome: Outcome = "success"


class ByModel(Closed):
    """A model picks, reading each candidate's description."""

    model: str


class ByParticipant(Closed):
    """A coordinator participant picks (a human one is 0.7's "manual")."""

    participant: str


class ByRandom(Closed):
    """Picked uniformly at random."""

    random: Literal[True]


class Choose(Closed):
    """Someone or something picks the next speaker among `among`."""

    kind: Literal["choose"]
    among: list[str] = Field(min_length=1)
    by: ByModel | ByParticipant | ByRandom
    prompt: str | None = None


class ToConversation(Closed):
    """Run another conversation as a sub-conversation, then continue."""

    kind: Literal["conversation"]
    conversation: str
    message: str | None = None
    return_to: Target | None = None
    writes: ContextKey | None = None


Target = Annotated[
    ToParticipant | Relative | Terminate | Choose | ToConversation,
    Field(discriminator="kind"),
]


class Transition(Strict):
    """When `when` holds after a turn, `set` is applied and `then` decides who speaks."""

    id: Id
    when: Condition
    then: Target
    priority: int = 0
    set: dict[ContextKey, JsonValue] | None = None


class Routing(Closed):
    """Transitions by priority, then the default target."""

    transitions: list[Transition] = Field(default_factory=list)
    default: Target | None = None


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

    packages: list[str] = Field(default_factory=list)
    ram_mb: int | None = Field(default=None, ge=1)


class Agent(Strict):
    """How the flow runs as one wactorz agent."""

    name: AgentName
    description: str | None = None
    subscribes: str | list[str] | None = None
    publishes: str | None = None
    schedule: Schedule | None = None
    schedule_input: JsonObject | None = None
    input_schema: JsonSchema | None = None
    output_schema: JsonSchema | None = None
    concurrency: int = Field(default=1, ge=1)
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


for _model in (AllAny, Not, ToConversation, Transition, Routing, Conversation, Flow):
    _ = _model.model_rebuild()
