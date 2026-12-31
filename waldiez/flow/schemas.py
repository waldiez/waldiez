# SPDX-License-Identifier: Apache-2.0
"""The JSON Schemas a flow carries: read without reaching for anything outside them.

A ``$ref`` may name any address, and the library that validates would fetch it:
a page, or a file of this machine. So here one points inside its own schema
(``#``, or ``#/$defs/address``), on every path, and a validator is given
nothing else to look in. Nor may one lead back to itself without going into the
value on the way, which never ends.

A schema that contains itself (a tree's) is one a person may ship. How long it
takes to match is the sender's to choose, though, as with one that is small
written down and huge once its ``$ref``s are followed: `unbounded` says so, for
the flow runner to refuse.
"""

from collections.abc import Iterator
from graphlib import CycleError, TopologicalSorter
from typing import TYPE_CHECKING
from urllib.parse import unquote

from jsonschema import Draft202012Validator
from pydantic import JsonValue
from referencing import Registry

from .model import JsonObject, JsonSchema

if TYPE_CHECKING:
    from jsonschema.protocols import Validator

#: Keywords whose value maps names (not keywords) to subschemas.
_NAMED_SUBSCHEMAS = frozenset(
    {"$defs", "definitions", "dependentSchemas", "patternProperties", "properties"}
)
#: Keywords whose value is data, never a schema.
_DATA = frozenset({"const", "default", "enum", "examples"})
#: Where schemas are kept to be named by a ``$ref``: nothing is matched against them there.
_KEPT = frozenset({"$defs", "definitions"})
#: Keywords whose subschemas are matched against a part of the value, not the value itself.
_INTO_THE_VALUE = frozenset(
    {
        "additionalItems",
        "additionalProperties",
        "contains",
        "items",
        "patternProperties",
        "prefixItems",
        "properties",
        "propertyNames",
        "unevaluatedItems",
        "unevaluatedProperties",
    }
)
#: The most subschemas a schema may be once its ``$ref``s are followed, and how deep they go.
MAX_SIZE = 1000
MAX_DEPTH = 64

Path = list[str | int]


def validator(schema: JsonSchema) -> "Validator":
    """What matches values against ``schema``, fetching nothing."""
    return Draft202012Validator(schema, registry=Registry())


def keywords(schema: JsonValue, at: Path | None = None) -> Iterator[tuple[Path, str, JsonValue]]:
    """Every keyword in ``schema``: its path, itself, and its value.

    A ``$ref`` may point anywhere in a schema, so every value is walked as one
    may be a schema, except data (``const``, ``enum``…) and the names a keyword
    such as ``properties`` maps from.
    """
    at = [] if at is None else at
    if isinstance(schema, list):
        for i, item in enumerate(schema):
            yield from keywords(item, [*at, i])
        return
    if not isinstance(schema, dict):
        return
    for key, value in schema.items():
        yield [*at, key], key, value
        if key in _DATA:
            continue
        if key in _NAMED_SUBSCHEMAS and isinstance(value, dict):
            for name, sub in value.items():
                yield from keywords(sub, [*at, key, name])
        else:
            yield from keywords(value, [*at, key])


def ref_problems(schema: JsonSchema) -> list[tuple[Path, str]]:
    """What is wrong with the references of ``schema`` (a valid one), each by its path."""
    found: list[tuple[Path, str]] = []
    for at, key, value in keywords(schema):
        if key in {"$dynamicRef", "$recursiveRef"}:
            found.append((at, f"{key} is not followed: use $ref"))
        elif key == "$id" and len(at) > 1:
            found.append((at, "only the whole schema can have a $id"))
        elif key == "$ref" and _target(schema, value) is None:
            found.append((at, "a $ref names a place in its own schema, as #/$defs/name does"))
    if found == [] and _in_a_cycle(_graph(schema), into_the_value=False):
        found.append(([], "its $refs lead back to where they started"))
    return found


def unbounded(schema: JsonSchema) -> str | None:
    """Why ``schema`` (one with no `ref_problems`) can take too long to match, if it can."""
    graph = _graph(schema)
    if _in_a_cycle(graph, into_the_value=True):
        return "a schema that contains itself"
    sizes: dict[int, int] = {}
    depths: dict[int, int] = {}
    inner = {node: [child for child, _ in children] for node, children in graph.items()}
    for node in TopologicalSorter(inner).static_order():
        sizes[node] = 1 + sum(sizes[child] for child in inner[node])
        depths[node] = 1 + max((depths[child] for child in inner[node]), default=0)
    if sizes[id(schema)] > MAX_SIZE or depths[id(schema)] > MAX_DEPTH:
        return "a schema this large once its $refs are followed"
    return None


#: What each schema (by identity) is matched through: the others, and whether against a part
#: of the value.
_Graph = dict[int, list[tuple[int, bool]]]


def _in_a_cycle(graph: _Graph, *, into_the_value: bool) -> bool:
    """Whether a schema leads back to itself, on any way or only on those that stay put."""
    try:
        TopologicalSorter(
            {
                n: [c for c, into in found if into_the_value or not into]
                for n, found in graph.items()
            }
        ).prepare()
    except CycleError:
        return True
    return False


def _graph(schema: JsonSchema) -> _Graph:
    graph: _Graph = {}
    waiting: list[JsonObject] = [schema]
    while waiting != []:
        node = waiting.pop()
        if id(node) in graph:
            continue
        children = list(_children(schema, node))
        graph[id(node)] = [(id(child), into) for child, into in children]
        waiting += [child for child, _ in children]
    return graph


def _children(root: JsonSchema, node: JsonObject) -> Iterator[tuple[JsonObject, bool]]:
    """The schemas matching ``node`` matches too, and whether against a part of the value."""
    for key, value in node.items():
        if key in _DATA or key in _KEPT:
            continue
        subs: list[JsonValue] = [value]
        if key == "$ref":
            subs = [_target(root, value)]
        elif isinstance(value, list):
            subs = value
        elif key in _NAMED_SUBSCHEMAS and isinstance(value, dict):
            subs = list(value.values())
        for sub in subs:
            if isinstance(sub, dict):
                yield sub, key in _INTO_THE_VALUE


def _target(root: JsonSchema, ref: JsonValue) -> JsonValue:
    """The schema ``ref`` names inside ``root``; None when there is none.

    Only what `keywords` walks as a schema is one. Data (a ``default``) and a map
    of names (all of ``properties``) are not, whatever they look like: what is
    checked nowhere would be matched all the same.
    """
    if ref == "#":
        return root
    if not isinstance(ref, str) or not ref.startswith("#/"):
        return None
    found: JsonValue = root
    names = False  # whether what was found maps names to schemas
    for part in unquote(ref[2:]).split("/"):
        name = part.replace("~1", "/").replace("~0", "~")
        if isinstance(found, dict):
            if not names and name in _DATA:
                return None
            found = found.get(name)
            names = not names and name in _NAMED_SUBSCHEMAS
        elif isinstance(found, list) and name.isdecimal() and int(name) < len(found):
            found = found[int(name)]
        else:
            return None
    return found if isinstance(found, (dict, bool)) and not names else None


__all__ = ["MAX_DEPTH", "MAX_SIZE", "keywords", "ref_problems", "unbounded", "validator"]
