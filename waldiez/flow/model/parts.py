# SPDX-License-Identifier: Apache-2.0
"""Models, tools and participants: what a flow's conversations are made of."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import (
    Field,
)

from .base import (
    Closed,
    ContextKey,
    Id,
    JsonObject,
    ModuleRef,
    NonEmpty,
    PackageRequirement,
    ProviderName,
    ResponseSchema,
    Strict,
    VariableName,
)

# ── models and tools ──────────────────────────────────────────────────────────


class ModelParams(Closed):
    """Sampling parameters. Closed: a key from data never reaches a provider unchecked."""

    temperature: float | None = Field(default=None, ge=0)
    max_tokens: int | None = Field(default=None, ge=1)


class Model(Strict):
    """A model a participant talks to. `system` is whatever wactorz runs on."""

    provider: ProviderName
    model: NonEmpty | None = None
    params: ModelParams | None = None


class RegisteredTool(Strict):
    """A tool registered with waldiez under `name` (entry-point group `waldiez.tools`)."""

    kind: Literal["registered"]
    name: NonEmpty
    description: str | None = None


class ModuleTool(Strict):
    """A function by `module:function` reference. Export only."""

    kind: Literal["module"]
    ref: ModuleRef
    description: str | None = None
    requires: list[PackageRequirement] = Field(default_factory=list)


class McpTool(Strict):
    """Tools from an MCP server: by `url`, by registered `server` name, or started by `command`."""

    kind: Literal["mcp"]
    description: str | None = None
    url: NonEmpty | None = None
    server: NonEmpty | None = None
    command: list[NonEmpty] | None = None
    env: list[VariableName] = Field(default_factory=list)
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


__all__ = [
    "AgentParticipant",
    "FunctionParticipant",
    "Handoffs",
    "HumanParticipant",
    "LlmParticipant",
    "McpTool",
    "Model",
    "ModelParams",
    "ModuleTool",
    "Participant",
    "RegisteredTool",
    "Tool",
]
