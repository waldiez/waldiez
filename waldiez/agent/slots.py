# SPDX-License-Identifier: Apache-2.0
"""How many runs a flow agent may have going, and how many it may start.

wactorz holds the messages of one topic, and the tasks, to ``concurrency``: each
topic to its own. A flow's ``concurrency`` is of all its runs, whatever started
them (a message on any topic, a task, a tick, the dashboard, a restart), so
the agent holds them itself, in `Slots`. `RunBudget` bounds what `Slots` cannot
see: runs that start each other in turn, through another flow, without end.
"""

import asyncio
import time
from collections import deque
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field

from .errors import RunBudgetError

#: What a budget is for, in seconds.
HOUR = 3600.0


class Slots:
    """The slots an agent's runs go in, and which runs have or want one."""

    def __init__(self, most: int) -> None:
        """``most`` runs at once."""
        self.most: int = most
        #: The runs that have a slot.
        self.going: set[str] = set()
        #: The runs that wait for one.
        self.waiting: set[str] = set()
        self._free: asyncio.Semaphore = asyncio.Semaphore(most)

    @asynccontextmanager
    async def held(self, run_id: str) -> AsyncGenerator[None]:
        """A slot for the run ``run_id``, waited for in turn."""
        self.waiting.add(run_id)
        try:
            _ = await self._free.acquire()
        finally:
            self.waiting.discard(run_id)
        self.going.add(run_id)
        try:
            yield
        finally:
            self.going.discard(run_id)
            self._free.release()


@dataclass
class RunBudget:
    """How many new runs an agent may start in an hour (None: any number)."""

    #: The agent's name, for what is said.
    name: str
    an_hour: int | None
    clock: Callable[[], float] = time.monotonic
    _started: deque[float] = field(default_factory=deque[float], init=False)

    def take(self) -> None:
        """One more run, or `RunBudgetError` when the last hour's were as many as may be."""
        if self.an_hour is None:
            return
        now = self.clock()
        while len(self._started) > 0 and now - self._started[0] >= HOUR:
            _ = self._started.popleft()
        if len(self._started) >= self.an_hour:
            raise RunBudgetError(self.name, self.an_hour)
        self._started.append(now)


__all__ = ["HOUR", "RunBudget", "Slots"]
