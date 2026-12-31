# SPDX-License-Identifier: Apache-2.0
"""Templates: plain substitution of dotted names, one string at a time.

Not `str.format`: its format specs and attribute access are a way in for a
file to reach objects it should not. A placeholder is ``{name}`` or
``{name.part.part}``; anything else in braces is literal text (a JSON example
in a prompt stays as written). Names are only ever keys of JSON objects, never
attributes. A string that is exactly one placeholder takes the value's own
type, so ``"{input.id}"`` stays a number; elsewhere values are inserted as
text, JSON-encoded when they are not strings.

Which names exist where is the loader's business (`waldiez.flow.checks`); at
run time a name is looked up in the mapping it is given, and a missing one is
``None`` alone or nothing inside text. That is what a context key written
somewhere, but not yet, looks like.

A value put in several times, turn after turn, grows past any machine's memory in
a few turns. So what a template makes is at most `MOST` characters, and a run's
context too (`weighed`); more is a `TooMuchTextError`.
"""

import enum
import json
import re
from collections.abc import Iterator, Mapping

from pydantic import JsonValue

#: ``{root}`` or ``{root.part...}``. Roots are lower-case words; parts may hold
#: the characters ids do, so ``{results.status-check}`` works.
PLACEHOLDER = re.compile(r"\{([a-z_]+(?:\.[A-Za-z0-9_-]+)*)\}")

#: What templates are rendered against: the names in reach, by root.
Names = Mapping[str, JsonValue]


#: The most characters a template may make, or a context hold, each value counted as one more.
MOST = 4_000_000


class TooMuchTextError(ValueError):
    """A template made more text than a run may hold."""

    def __init__(self) -> None:
        """The error, saying how much is too much."""
        super().__init__(f"a template made more than {MOST} characters")


class _Missing(enum.Enum):
    """A step of a path that is not there (distinct from a present ``null``)."""

    MISSING = enum.auto()


def placeholders(text: str) -> list[list[str]]:
    """Every placeholder in ``text``, as its dotted name split into parts."""
    return [m.group(1).split(".") for m in PLACEHOLDER.finditer(text)]


def leaves(value: JsonValue, path: str = "") -> Iterator[tuple[str, str]]:
    """Every string inside ``value``, with its JSON pointer below ``path``."""
    if isinstance(value, str):
        yield path, value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield from leaves(item, f"{path}/{_escape(key)}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from leaves(item, f"{path}/{index}")


def lookup(names: Names, parts: list[str]) -> JsonValue:
    """The value at ``parts`` inside ``names``, or None where a step is missing."""
    found = _walk(dict(names), parts)
    return None if found is _Missing.MISSING else found


def path_exists(value: JsonValue, parts: list[str]) -> bool:
    """Whether every step of ``parts`` is present inside ``value``."""
    return _walk(value, parts) is not _Missing.MISSING


def render(text: str, names: Names) -> JsonValue:
    """One template string, with ``names`` substituted."""
    whole = PLACEHOLDER.fullmatch(text)
    if whole is not None:
        return lookup(names, whole.group(1).split("."))
    left = MOST

    def put_in(found: re.Match[str]) -> str:
        nonlocal left
        said = as_text(lookup(names, found.group(1).split(".")))
        left -= len(said)
        if left < 0:
            raise TooMuchTextError
        return said

    return PLACEHOLDER.sub(put_in, text)


def render_leaves(value: JsonValue, names: Names) -> JsonValue:
    """``value`` with every string inside it rendered on its own."""
    if isinstance(value, str):
        return render(value, names)
    if isinstance(value, dict):
        return {key: render_leaves(item, names) for key, item in value.items()}
    if isinstance(value, list):
        return [render_leaves(item, names) for item in value]
    return value


def render_object(value: Mapping[str, JsonValue], names: Names) -> dict[str, JsonValue]:
    """A JSON object with every string inside it rendered on its own."""
    return weighed({key: render_leaves(item, names) for key, item in value.items()})


def weighed(value: dict[str, JsonValue]) -> dict[str, JsonValue]:
    """``value``, if it is no more than `MOST` written out: one in it twice counts twice."""
    left = MOST
    waiting: list[JsonValue] = [value]
    while waiting != []:
        item = waiting.pop()
        left -= 1
        if isinstance(item, str):
            left -= len(item)
        elif isinstance(item, dict):
            left -= sum(map(len, item))
            waiting += item.values()
        elif isinstance(item, list):
            waiting += item
        if left < 0:
            raise TooMuchTextError
    return value


def _walk(value: JsonValue, parts: list[str]) -> JsonValue | _Missing:
    current = value
    for part in parts:
        if not isinstance(current, dict) or part not in current:
            return _Missing.MISSING
        current = current[part]
    return current


def json_equal(left: JsonValue, right: JsonValue) -> bool:
    """Equality as JSON has it: ``true`` is not ``1``, ``0`` is not ``false``, ``1`` is ``1.0``.

    Python's ``==`` says ``True == 1``; every engine compares context values
    this way instead, so a flow routes the same on each.
    """
    if isinstance(left, bool) or isinstance(right, bool):
        return isinstance(left, bool) and isinstance(right, bool) and left is right
    if isinstance(left, int | float) and isinstance(right, int | float):
        return left == right
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(map(json_equal, left, right))
    if isinstance(left, dict) and isinstance(right, dict):
        return left.keys() == right.keys() and all(json_equal(v, right[k]) for k, v in left.items())
    return type(left) is type(right) and left == right


def as_text(value: JsonValue) -> str:
    """A value as text: strings as they are, null as nothing, the rest as JSON."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False)


def _escape(key: str) -> str:
    return key.replace("~", "~0").replace("/", "~1")


__all__ = [
    "MOST",
    "PLACEHOLDER",
    "Names",
    "TooMuchTextError",
    "as_text",
    "json_equal",
    "leaves",
    "lookup",
    "path_exists",
    "placeholders",
    "render",
    "render_leaves",
    "render_object",
    "weighed",
]
