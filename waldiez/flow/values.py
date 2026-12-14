# SPDX-License-Identifier: Apache-2.0
"""JSON as the format reads it: strictly, with none of Python's extras.

Python's ``json`` reads ``NaN``, ``Infinity`` and ``-Infinity``, which JSON
does not have and other readers of the same file or reply would refuse.
"""

import json
from typing import cast

from pydantic import JsonValue


class NotJsonError(ValueError):
    """A constant Python's json reads but JSON does not have (NaN, Infinity)."""

    def __init__(self, constant: str) -> None:
        """The error naming ``constant``."""
        super().__init__(f"{constant} is not a JSON value")


def strict_json(text: str) -> JsonValue:
    """``text`` read as JSON; raises ``ValueError`` (``json.JSONDecodeError``, `NotJsonError`)."""
    try:
        return cast("JsonValue", json.loads(text, parse_constant=_not_json))
    except RecursionError:
        msg = "it is nested too deep to be read"
        raise ValueError(msg) from None


def _not_json(constant: str) -> JsonValue:
    raise NotJsonError(constant)


__all__ = ["NotJsonError", "strict_json"]
