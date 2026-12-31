# SPDX-License-Identifier: Apache-2.0
"""What a run connects to once and keeps to its end: its MCP servers.

So a server that holds something (an open page, a session) still has it at the next turn.
"""

import asyncio
from collections.abc import AsyncGenerator, Callable, Hashable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from contextvars import ContextVar

Connect = Callable[[], AbstractAsyncContextManager[object]]

#: How long a server has to leave, once told to, before it is left behind.
CLOSE_S = 10.0


class _Connection:
    """One connection: made, kept and closed in a task of its own, as an MCP client needs."""

    def __init__(self, connect: Connect) -> None:
        self._over: asyncio.Event = asyncio.Event()
        self.made: asyncio.Future[object] = asyncio.get_running_loop().create_future()
        self.task: asyncio.Task[None] = asyncio.create_task(self._keep(connect))

    async def _keep(self, connect: Connect) -> None:
        try:
            async with connect() as made:
                self.made.set_result(made)
                _ = await self._over.wait()
        except Exception as problem:  # noqa: BLE001  # raised to who asked for it, below
            if not self.made.done():
                self.made.set_exception(problem)
                _ = self.made.exception()  # who asked may have gone
        # Lost once made, it is found so by the next call on it.

    async def close(self) -> None:
        self._over.set()
        if not self.made.done():
            _ = self.task.cancel()
        _, late = await asyncio.wait({self.task}, timeout=CLOSE_S)
        for task in late:
            _ = task.cancel()


class Kept:
    """The connections of one run."""

    def __init__(self) -> None:
        """None is made before it is asked for."""
        self._connections: dict[Hashable, _Connection] = {}

    async def get(self, key: Hashable, connect: Connect) -> object:
        """What ``connect`` gives, connected once for ``key``; again if that has been lost."""
        found = self._connections.get(key)
        if found is None or found.task.done():
            found = self._connections[key] = _Connection(connect)
        return await asyncio.shield(found.made)

    async def drop(self, key: Hashable) -> None:
        """Close the connection for ``key``: the next to ask has a new one."""
        found = self._connections.pop(key, None)
        if found is not None:
            await found.close()

    async def close(self) -> None:
        """Close them all."""
        _ = await asyncio.gather(*(each.close() for each in self._connections.values()))


#: The connections of the run going on; None where there is none, or it may stop and go on
#: elsewhere (a LangGraph graph).
KEPT: ContextVar[Kept | None] = ContextVar("kept", default=None)


@asynccontextmanager
async def for_a_run() -> AsyncGenerator[None]:
    """Keep what is connected to meanwhile, to the end."""
    kept = Kept()
    token = KEPT.set(kept)
    try:
        yield
    finally:
        KEPT.reset(token)
        await kept.close()


__all__ = ["KEPT", "Kept", "for_a_run"]
