# SPDX-License-Identifier: Apache-2.0
"""What a flow agent answers wactorz's main with: words, never orders.

main puts the answer of an agent it asked among its own model's words, then does what is
written there as ``@name do this`` (wactorz 0.8.3). A run's output holds what models,
people and web pages said, so any of them could have main ask an agent, or have one
install a package.
"""

import re
from typing import cast

from pydantic import JsonValue

#: The actor that does what its own words say.
MAIN = "main"
#: An ``@name`` that main would read as asking ``name``: with a space after it, or at the end.
_MENTION = re.compile(r"@(?=[\w][\w-]*(?:\s|$))")
#: Put after the ``@``, where it is not seen: what follows is no name then.
_JOINER = "\u2060"


def only_said(value: JsonValue) -> JsonValue:
    """``value`` with nothing in it that main would do, reading the same to a person."""
    if isinstance(value, str):
        return _MENTION.sub(f"@{_JOINER}", value)
    if isinstance(value, dict):
        return {cast("str", only_said(key)): only_said(item) for key, item in value.items()}
    if isinstance(value, list):
        return [only_said(item) for item in value]
    return value


__all__ = ["MAIN", "only_said"]
