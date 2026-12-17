# SPDX-License-Identifier: Apache-2.0
"""What a model's turn is held to: an object matching its schema, and so many rounds of tools."""

import json
from typing import TYPE_CHECKING, cast

from jsonschema import Draft202012Validator
from pydantic import JsonValue
from referencing import Registry

from .parts import JsonObject, TurnFailedError

if TYPE_CHECKING:
    from jsonschema.protocols import Validator

#: How many replies one turn may ask of its model when it calls tools.
MAX_TOOL_ROUNDS = 10
#: How many times a reply that does not match its schema is asked for again.
REPLY_RETRIES = 2
#: How many of its problems are named.
NAMED_PROBLEMS = 5
#: What stands for a reply that says nothing, where a model is shown it.
NO_REPLY = "(no reply)"


def in_json(schema: JsonObject) -> str:
    """What a model is told when its reply is to match ``schema``."""
    return (
        "Your reply is one JSON object and nothing else: no words around it and no code"
        f" fence. It matches this JSON Schema:\n{json.dumps(schema, ensure_ascii=False)}"
    )


def again(problems: list[str]) -> str:
    """What a model is told of a reply with ``problems``."""
    named = "; ".join(problems[:NAMED_PROBLEMS])
    return (
        f"That reply does not match the JSON Schema: {named}. Reply again, with only the JSON"
        " object."
    )


def mismatch(who: str, problems: list[str]) -> TurnFailedError:
    """The failure of a turn whose reply still does not match its schema."""
    more = len(problems) - NAMED_PROBLEMS
    rest = f" (and {more} more)" if more > 0 else ""
    named = "; ".join(problems[:NAMED_PROBLEMS])
    return TurnFailedError(f"{who}'s reply does not match its response_schema: {named}{rest}")


def schema_problems(schema: JsonObject, value: JsonValue) -> list[str]:
    """What is wrong with ``value`` by a JSON Schema (which fetches nothing), where it is."""
    found = [
        ("".join(f"/{part}" for part in error.absolute_path), error.message)
        for error in _validator(schema).iter_errors(value)
    ]
    return [f"at {at}: {why}" if at != "" else why for at, why in sorted(found)]


def _validator(schema: JsonObject) -> "Validator":
    return Draft202012Validator(schema, registry=Registry())


def read_reply(schema: JsonObject, text: str) -> tuple[JsonValue, list[str]]:
    """The object in a reply, and what is wrong with it: all of it, or amid other words."""
    reply = text.strip()
    start, end = reply.find("{"), reply.rfind("}")
    parts = [reply] if start == -1 or end < start else [reply, reply[start : end + 1]]
    why = ""
    for part in parts:
        try:
            value = cast("JsonValue", json.loads(part, parse_constant=_not_json))
        except ValueError as problem:
            why = str(problem)
            continue
        return value, schema_problems(schema, value)
    return None, [f"it is not JSON ({why})"]


def _not_json(constant: str) -> None:
    """Refuse what Python reads and JSON does not have."""
    problem = f"{constant} is not a JSON value"
    raise ValueError(problem)


__all__ = [
    "MAX_TOOL_ROUNDS",
    "NO_REPLY",
    "REPLY_RETRIES",
    "again",
    "in_json",
    "mismatch",
    "read_reply",
    "schema_problems",
]
