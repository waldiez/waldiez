# SPDX-License-Identifier: Apache-2.0
"""Routing: the conditions a transition holds on, and the targets it goes to."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import (
    Field,
    JsonValue,
)

from .base import (
    Closed,
    ContextKey,
    ContextPath,
    Id,
    Outcome,
    Strict,
)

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
    """The turn that just ended says this text, anywhere in it (`waldiez.flow.texts`)."""

    kind: Literal["text_contains"]
    text: str = Field(min_length=1)
    case_sensitive: bool = False


class TextEquals(Closed):
    """The turn that just ended says only this text (`waldiez.flow.texts`).

    The whitespace and punctuation around the turn's text and this one are left out.
    """

    kind: Literal["text_equals"]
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
    Always | From | ToolCalled | ContextEquals | TextContains | TextEquals | AllAny | Not,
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


for _model in (AllAny, Not, ToConversation, Transition, Routing):
    _ = _model.model_rebuild()


__all__ = [
    "AllAny",
    "Always",
    "ByModel",
    "ByParticipant",
    "ByRandom",
    "Choose",
    "Condition",
    "ContextEquals",
    "From",
    "Not",
    "Relative",
    "Routing",
    "Target",
    "Terminate",
    "TextContains",
    "TextEquals",
    "ToConversation",
    "ToParticipant",
    "ToolCalled",
    "Transition",
]
