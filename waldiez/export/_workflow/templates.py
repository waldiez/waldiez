# SPDX-License-Identifier: Apache-2.0
"""Templates, and what a turn's text matches.

A placeholder is ``{name}`` or ``{name.part.part}``; anything else in braces is
text. A string that is one placeholder takes the value's own type; elsewhere a
value is put in as text, as JSON when it is not a string. The names are
``input``, ``context`` (the conversation's), ``last`` (the last turn's ``text``
and ``speaker``), ``previous`` and ``results``; one that is missing is nothing.
"""

import json
import re
import unicodedata
from collections.abc import Mapping

from pydantic import JsonValue

PLACEHOLDER = re.compile(r"\{([a-z_]+(?:\.[A-Za-z0-9_-]+)*)\}")

#: What templates are rendered against.
Names = Mapping[str, JsonValue]


def find(value: JsonValue, dotted: str) -> tuple[bool, JsonValue]:
    """Whether there is something at the ``dotted`` path in ``value``, and what."""
    for part in dotted.split("."):
        if not isinstance(value, dict) or part not in value:
            return False, None
        value = value[part]
    return True, value


def render(text: str, names: Names) -> JsonValue:
    """``text`` with its placeholders filled in."""
    held = dict(names)
    whole = PLACEHOLDER.fullmatch(text)
    if whole is not None:
        return find(held, whole.group(1))[1]
    return PLACEHOLDER.sub(lambda m: as_text(find(held, m.group(1))[1]), text)


def render_all(value: JsonValue, names: Names) -> JsonValue:
    """``value`` with every string in it rendered."""
    if isinstance(value, str):
        return render(value, names)
    if isinstance(value, dict):
        return {key: render_all(item, names) for key, item in value.items()}
    if isinstance(value, list):
        return [render_all(item, names) for item in value]
    return value


def render_object(value: Mapping[str, JsonValue], names: Names) -> dict[str, JsonValue]:
    """A JSON object with every string in it rendered."""
    return {key: render_all(item, names) for key, item in value.items()}


def as_text(value: JsonValue) -> str:
    """A value as text: a string as it is, null as nothing, the rest as JSON."""
    if value is None:
        return ""
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def json_equal(left: JsonValue, right: JsonValue) -> bool:
    """Equality as JSON has it: ``true`` is not ``1``, and ``1`` is ``1.0``."""
    if isinstance(left, bool) or isinstance(right, bool):
        return left is right
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(map(json_equal, left, right))
    if isinstance(left, dict) and isinstance(right, dict):
        return left.keys() == right.keys() and all(json_equal(v, right[k]) for k, v in left.items())
    return left == right


def says(said: str, text: str, *, equals: bool, case_sensitive: bool) -> bool:
    """Whether ``said`` contains ``text``, or (``equals``) is it.

    For ``equals`` the whitespace and punctuation around both are left out, so
    "Bye!" is "bye".
    """
    if equals:
        said, text = _bare(said), _bare(text)
    if not case_sensitive:
        said, text = said.casefold(), text.casefold()
    return said == text if equals else text in said


def _bare(text: str) -> str:
    start, end = 0, len(text)
    while start < end and _edge(text[start]):
        start += 1
    while end > start and _edge(text[end - 1]):
        end -= 1
    return text[start:end]


def _edge(char: str) -> bool:
    return char.isspace() or unicodedata.category(char).startswith("P")


__all__ = [
    "Names",
    "as_text",
    "find",
    "json_equal",
    "render",
    "render_all",
    "render_object",
    "says",
]
