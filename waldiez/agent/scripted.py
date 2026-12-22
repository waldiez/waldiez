# SPDX-License-Identifier: Apache-2.0
"""wactorz's ``fake`` provider, made to take a flow to its end.

It answers every turn itself, with no model or key, but with the same text each time,
and refuses a request that offers tools. A flow asks it for more: a pick of who speaks
next, a reply that matches a JSON Schema, a turn with tools offered (a tool, or a handoff,
which a model is offered as one). Here it answers each as the flow asked, by the words
every engine asks them with (`waldiez.engine.native.picks`, ``REPLY_AS_JSON``): a pick is
one of the candidates, in turn as the conversation grows; a structured reply is the
simplest object its schema takes, its words the fake's own; a turn offered tools calls
none. What its script (``LLM_FAKE_SCRIPT``) says is kept when it already is such an
answer: a candidate's name, or JSON its schema takes. Every other provider is left as it is.
"""

import json
from collections.abc import Mapping
from typing import cast

from pydantic import JsonValue
from wactorz.agents.function_agent import MeteredLLM
from wactorz.agents.llm.base import ToolCompletion
from wactorz.agents.llm.providers.fake import DEFAULT_REPLY, FakeProvider

from waldiez.engine.history import Message
from waldiez.engine.native import PICK_CANDIDATES, PICK_ONE, REPLY_AS_JSON, Completer
from waldiez.engine.native.ports import ToolMessage
from waldiez.engine.tools import ToolSpec
from waldiez.flow.model import JsonSchema
from waldiez.flow.schemas import validator
from waldiez.flow.values import strict_json

#: How deep a schema is followed (through its ``$ref`` too) before giving up on an object for it.
MOST_DEPTH = 32


class _Scripted:
    """The fake provider (or it as an agent meters it), answering as the flow asks."""

    def __init__(self, fake: Completer) -> None:
        self._fake: Completer = fake

    async def complete(
        self, messages: list[Message], system: str = "", **kwargs: float
    ) -> tuple[str, Mapping[str, object]]:
        text, usage = await self._fake.complete(messages, system, **kwargs)
        return _answer(system, len(messages), text), usage

    async def complete_with_tools(
        self, messages: list[ToolMessage], tools: list[ToolSpec], system: str = "", **kwargs: float
    ) -> ToolCompletion:
        _ = tools
        # It calls no tool, so no call's result is among them: they are all plain messages.
        text, usage = await self.complete(cast("list[Message]", messages), system, **kwargs)
        return ToolCompletion(text, dict(usage))


def is_fake(completer: Completer | None) -> bool:
    """Whether ``completer`` is wactorz's fake provider, as it is or as an agent meters it."""
    metered = isinstance(completer, MeteredLLM)
    provider = cast("object", completer.provider) if metered else completer
    return isinstance(provider, FakeProvider)


def scripted(completer: Completer) -> Completer:
    """``completer``, which answers as a flow asks even when it is the fake provider."""
    return _Scripted(completer) if is_fake(completer) else completer


def answering_tools(completer: Completer | None) -> Completer | None:
    """`scripted`, for a run that may have no system model."""
    return None if completer is None else scripted(completer)


def _answer(system: str, said: int, text: str) -> str:
    """What the fake says to ``system``, ``said`` messages in, rather than its ``text``."""
    if PICK_CANDIDATES in system and PICK_ONE in system:
        listed = system.rsplit(PICK_CANDIDATES, maxsplit=1)[-1].split(PICK_ONE, maxsplit=1)[0]
        among = [line[2:].split(": ")[0] for line in listed.splitlines() if line.startswith("- ")]
        if text.strip() in among:  # its script's pick
            return text.strip()
        return among[said % len(among)] if among != [] else text
    if REPLY_AS_JSON in system:
        try:
            schema = cast("object", json.loads(system.rsplit(REPLY_AS_JSON, maxsplit=1)[-1]))
        except json.JSONDecodeError:
            return text
        if isinstance(schema, dict):
            return _structured(cast("JsonSchema", schema), text)
    return text


def _structured(schema: JsonSchema, text: str) -> str:
    """The simplest object ``schema`` takes, as JSON; ``text`` when none is found."""
    try:
        made = _instance(schema, schema, 0)
    except _NoInstanceError:
        return text
    if _taken(schema, text) or not _taken(schema, json.dumps(made, ensure_ascii=False)):
        return text  # its script's own answer, or no better one
    return json.dumps(made, ensure_ascii=False)


def _taken(schema: JsonSchema, text: str) -> bool:
    """Whether ``text`` is JSON that ``schema`` takes."""
    try:
        given = strict_json(text)
    except ValueError:
        return False
    return not any(True for _ in validator(schema).iter_errors(given))


class _NoInstanceError(Exception):
    """A schema this module cannot make an instance of (it is then not answered by one)."""


def _instance(schema: object, root: JsonSchema, depth: int) -> JsonValue:  # noqa: C901, PLR0911  # one case a keyword
    """The simplest value ``schema`` (within ``root``) takes."""
    if depth > MOST_DEPTH or not isinstance(schema, dict):
        raise _NoInstanceError
    given = cast("dict[str, JsonValue]", schema)
    if "const" in given:
        return given["const"]
    enum = given.get("enum")
    if isinstance(enum, list) and enum != []:
        return enum[0]
    ref = given.get("$ref")
    if isinstance(ref, str):
        return _instance(_pointed(ref, root), root, depth + 1)
    for each in ("anyOf", "oneOf", "allOf"):
        options = given.get(each)
        if isinstance(options, list) and options != []:
            return _instance(options[0], root, depth + 1)
    kind = given.get("type")
    if isinstance(kind, list):
        kind = next((k for k in kind if k != "null"), "null")
    if kind == "object" or (kind is None and "properties" in given):
        return _object(given, root, depth)
    if kind == "array":
        least = given.get("minItems")
        count = least if isinstance(least, int) else 0
        return [_instance(given.get("items", {}), root, depth + 1) for _ in range(count)]
    if kind in {"integer", "number"}:
        return _number(given)
    if kind == "boolean":
        return False
    if kind == "null":
        return None
    return _string(given)


def _object(given: Mapping[str, JsonValue], root: JsonSchema, depth: int) -> JsonValue:
    """An object with only the properties ``given`` requires."""
    properties = given.get("properties")
    own = properties if isinstance(properties, dict) else {}
    required = given.get("required")
    names = (
        [name for name in required if isinstance(name, str)] if isinstance(required, list) else []
    )
    return {name: _instance(own.get(name, {}), root, depth + 1) for name in names}


def _number(given: Mapping[str, JsonValue]) -> int:
    """The least whole number ``given`` takes, 0 when it allows it."""
    least, above = given.get("minimum"), given.get("exclusiveMinimum")
    if isinstance(least, int | float) and least > 0:
        return int(-(-least // 1))
    if isinstance(above, int | float) and above >= 0:
        return int(above // 1) + 1
    return 0


def _string(given: Mapping[str, JsonValue]) -> str:
    """The fake's own words, cut or filled to the length ``given`` asks."""
    shortest, longest = given.get("minLength"), given.get("maxLength")
    words = DEFAULT_REPLY
    if isinstance(longest, int):
        words = words[:longest]
    if isinstance(shortest, int) and len(words) < shortest:
        words = words.ljust(shortest, ".")
    return words


def _pointed(ref: str, root: JsonSchema) -> object:
    """What the local reference ``ref`` (``#/…``) names in ``root``."""
    if not ref.startswith("#"):
        raise _NoInstanceError
    found: object = root
    for part in [p for p in ref[1:].split("/") if p != ""]:
        key = part.replace("~1", "/").replace("~0", "~")
        within = cast("dict[str, object]", found) if isinstance(found, dict) else {}
        if key not in within:
            raise _NoInstanceError
        found = within[key]
    return found


__all__ = ["answering_tools", "is_fake", "scripted"]
