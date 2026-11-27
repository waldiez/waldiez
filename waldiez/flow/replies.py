# SPDX-License-Identifier: Apache-2.0
"""What a structured reply must be, whichever engine produced it.

An `llm` participant with a ``response_schema`` replies with a JSON object
that matches it; that object is what its ``writes`` stores and what routing
reads. How an engine gets the object from its model (instructions, a provider's
own structured mode, a tool) is the engine's business; what counts as a match is
decided here, once, with the full JSON Schema the flow gives.
"""

from typing import TYPE_CHECKING

from jsonschema import Draft202012Validator
from pydantic import JsonValue

from .errors import pointer
from .model import JsonSchema

if TYPE_CHECKING:
    from jsonschema.protocols import Validator

#: How many of a reply's problems are named; the rest are counted.
NAMED_PROBLEMS = 5


def reply_problems(schema: JsonSchema, value: JsonValue) -> list[str]:
    """What is wrong with ``value`` as a reply matching ``schema``, in a stable order.

    Each problem names where it is (a JSON pointer into the reply) unless it is
    about the whole reply. Empty when ``value`` matches.
    """
    found = [(pointer(e.absolute_path), e.message) for e in _validator(schema).iter_errors(value)]
    return [f"at {at}: {message}" if at != "" else message for at, message in sorted(found)]


def _validator(schema: JsonSchema) -> "Validator":
    return Draft202012Validator(schema)


def mismatch(who: str, problems: list[str]) -> str:
    """Why ``who``'s reply was not taken, naming its first problems."""
    named = "; ".join(problems[:NAMED_PROBLEMS])
    more = len(problems) - NAMED_PROBLEMS
    rest = f" (and {more} more)" if more > 0 else ""
    return f"{who}'s reply does not match its response_schema: {named}{rest}"


__all__ = ["NAMED_PROBLEMS", "mismatch", "reply_problems"]
