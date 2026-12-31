# SPDX-License-Identifier: Apache-2.0
"""Tools in a file whose annotations are only names until they are read."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from decimal import Decimal

Mood = Literal["calm", "cross"]


def answer(mood: Mood, times: int = 1) -> str:
    """Answer in a mood."""
    return mood * times


def price(times: int) -> Decimal:
    """What it returns is imported for type checkers only."""
    return times  # type: ignore[return-value]  # pyright: ignore[reportReturnType]
