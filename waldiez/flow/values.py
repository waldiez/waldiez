# SPDX-License-Identifier: Apache-2.0
"""JSON as the format reads it: strictly, with none of Python's extras.

Python's ``json`` reads ``NaN``, ``Infinity`` and ``-Infinity``, which JSON
does not have and other readers of the same file or reply would refuse. It also
reads arrays and objects nested as deep as the text goes, or stops where its own
recursion does, which differs between Python versions; what reads the value next
(the models, the schemas) recurses too. So nesting has a limit of its own, found
before anything is read.
"""

import itertools
import json
import math
import re
from typing import cast

from pydantic import JsonValue

#: How deep arrays and objects may be nested: far more than a flow or a reply needs.
MOST_NESTING = 256
#: A JSON string, escapes and all: what may hold brackets that nest nothing. One left open
#: goes to the end, and nothing is read twice (`*+`): text cut short, as a tool's result or
#: a log may be, would otherwise be read to its end again from every quote in it.
_STRING = re.compile(r'"(?:[^"\\]++|\\.)*+"?', re.DOTALL)
#: What opens or closes an array or an object.
_BRACKET = re.compile(r"[\[\]{}]")


class NotJsonError(ValueError):
    """A constant Python's json reads but JSON does not have (NaN, Infinity)."""

    def __init__(self, constant: str) -> None:
        """The error naming ``constant``."""
        super().__init__(f"{constant} is not a JSON value")


class TooDeepError(ValueError):
    """JSON whose arrays and objects are nested deeper than `MOST_NESTING`."""

    def __init__(self) -> None:
        """The error saying how deep JSON may go."""
        super().__init__(f"it is nested too deep to be read (at most {MOST_NESTING} levels)")


def strict_json(text: str) -> JsonValue:
    """``text`` read as JSON; raises ``ValueError`` (`NotJsonError`, `TooDeepError` among them)."""
    if _deepest(text) > MOST_NESTING:
        raise TooDeepError
    return cast("JsonValue", json.loads(text, parse_constant=_not_json, parse_float=_finite))


def _deepest(text: str) -> int:
    """How deep ``text``'s arrays and objects nest, counting no bracket inside a string."""
    bare = _STRING.sub('""', text)
    steps = (1 if found.group() in "[{" else -1 for found in _BRACKET.finditer(bare))
    return max(itertools.accumulate(steps, initial=0))


def _not_json(constant: str) -> JsonValue:
    raise NotJsonError(constant)


def _finite(written: str) -> float:
    """The number ``written``; too large for a float, it would be an infinity, not JSON."""
    value = float(written)
    if math.isinf(value):
        raise NotJsonError(written)
    return value


__all__ = ["MOST_NESTING", "NotJsonError", "TooDeepError", "strict_json"]
