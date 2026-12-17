# SPDX-License-Identifier: Apache-2.0
"""Who speaks next: what a conversation's ``route`` is given after each turn, and may return.

``route`` is a function of the turn just taken. It returns who speaks next, by id, or:

- `End`: the conversation is over.
- `Call`: another conversation runs, and its result is told in this one.
- `Pick`: a model, a person or chance picks the next.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import cast

from pydantic import JsonValue

from waldiez.export._workflow.parts import End, JsonObject, Participant
from waldiez.export._workflow.templates import Names, find, json_equal, render_object, says
from waldiez.export._workflow.wactorz.models import Model


@dataclass(frozen=True)
class Turn:
    """A turn just taken."""

    #: Who took it, by id.
    by: str
    text: str
    #: The flow's tools it called.
    tools: tuple[str, ...]
    #: The conversation's context, this turn's own writes in it.
    context: JsonObject
    #: The conversation's participants, in turn order.
    order: tuple[str, ...]
    #: What templates see.
    names: Names

    @property
    def following(self) -> str:
        """Who is after its speaker in turn order, the first after the last."""
        return self.order[(self.order.index(self.by) + 1) % len(self.order)]

    def says(self, text: str, *, exactly: bool = False, case_sensitive: bool = False) -> bool:
        """Whether it contains ``text``, or (``exactly``) is it, punctuation around it aside."""
        return says(self.text, text, equals=exactly, case_sensitive=case_sensitive)

    def called(self, tool: str) -> bool:
        """Whether its speaker called ``tool``."""
        return tool in self.tools

    def left(self, key: str, value: JsonValue) -> bool:
        """Whether the context has ``value`` at ``key``, a dotted path."""
        there, found = find(cast("JsonValue", self.context), key)
        return there and json_equal(found, value)

    def set(self, values: JsonObject) -> None:
        """Put ``values`` in the context, their templates filled in."""
        self.context.update(render_object(values, self.names))


@dataclass(frozen=True)
class Call:
    """Run ``conversation``, post its result here, and go on to ``then``."""

    conversation: str
    #: What opens it, a template; by default, its own message.
    message: str | None = None
    #: The context key its result goes to.
    writes: str | None = None
    #: What comes after it; by default, whoever spoke last speaks again.
    then: "Next | None" = None


@dataclass(frozen=True)
class Pick:
    """The next speaker is picked ``among`` these, ``by`` a participant or a model, or at random."""

    among: Sequence[str]
    by: Participant | Model | None = None
    #: What they are asked, a template.
    prompt: str | None = None


#: What comes after a turn.
Next = str | End | Call | Pick


__all__ = ["Call", "Next", "Pick", "Turn"]
