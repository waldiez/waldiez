# SPDX-License-Identifier: Apache-2.0
"""The tools a reply calls, called one after the other."""

import asyncio
from collections.abc import AsyncGenerator, Sequence
from contextlib import asynccontextmanager, suppress

#: How long a call waits for those before it to come: one may be answered by another middleware.
LATE_S = 1.0


class InOrder:
    """The calls of one reply, made in its order.

    LangGraph starts them all at once, and which comes first is not the reply's to say.
    """

    def __init__(self) -> None:
        """No reply has called any yet."""
        self._order: list[str] = []
        self._to_come: set[str] = set()
        self._all_here: asyncio.Event = asyncio.Event()
        self._waiting: list[str] = []
        self._busy: bool = False
        self._changed: asyncio.Condition = asyncio.Condition()

    def expect(self, calls: Sequence[str]) -> None:
        """A reply made ``calls``, by their ids."""
        self._order = [*calls]
        self._to_come = {*calls}
        self._all_here.clear()

    @asynccontextmanager
    async def turn_of(self, call: str) -> AsyncGenerator[None]:
        """Once those before ``call`` are done, and while no other is made.

        A run taken up again has no reply that made it: its calls go as they come.
        """
        self._waiting.append(call)
        self._to_come.discard(call)
        if self._to_come == set():
            self._all_here.set()
        with suppress(TimeoutError):
            async with asyncio.timeout(LATE_S):
                _ = await self._all_here.wait()
        async with self._changed:
            _ = await self._changed.wait_for(lambda: not self._busy and self._first() == call)
            self._waiting.remove(call)
            self._busy = True
        try:
            yield
        finally:
            async with self._changed:
                self._busy = False
                self._changed.notify_all()

    def _first(self) -> str:
        """Which of those waiting the reply called first."""
        place = {call: n for n, call in enumerate(self._order)}
        return min(self._waiting, key=lambda call: place.get(call, 0))


__all__ = ["InOrder"]
