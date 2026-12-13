# SPDX-License-Identifier: Apache-2.0
"""A flow agent's timer: a run for each tick of the flow's ``schedule``.

wactorz says when a schedule fires (`wactorz.schedules`), and the timer starts a
run at each tick, without waiting for it. Scheduled runs have slots of their
own, as many as the flow's ``concurrency``: a tick that finds them all taken
waits for one, in order, however many wait. The agent stopping loses the ticks
that wait; a run that had started is kept, to be resumed as any run is.

The last tick is kept in the agent's state, so that a restart neither runs a
``once`` again nor starts an interval over. It counts for the schedule it was
of: another one starts afresh. A tick missed while nothing ran is not made up for.
"""

import asyncio
import logging
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import cast

from pydantic import JsonValue
from wactorz.schedules import ScheduleError, check_schedule, next_fire, ticks

from waldiez.flow import Problem
from waldiez.flow.model import JsonObject
from waldiez.flow.schedules import Schedule

from .detached import DetachedRuns

#: The persisted key of the last tick: the schedule it was of, and its moment.
TICK_KEY = "waldiez_last_tick"

logger = logging.getLogger(__name__)


def schedule_refusals(schedule: Schedule | None) -> list[Problem]:
    """What only wactorz can judge in ``schedule``: a cron expression, and what reads one."""
    if schedule is None:
        return []
    try:
        check_schedule(_spec(schedule))
    except ScheduleError as why:
        return [Problem("/agent/schedule", str(why))]
    return []


@dataclass
class RunTimer:
    """Starts ``run`` with a new run's id at each tick of ``schedule``."""

    #: The agent's name, for what is logged.
    name: str
    schedule: Schedule
    #: How many scheduled runs may go at once.
    at_most: int
    run: Callable[[str], Awaitable[JsonValue]]
    recall: Callable[[str, object], object]
    persist: Callable[[str, object], None]
    #: The scheduled runs going, and the ticks waiting for a slot.
    runs: DetachedRuns = field(default_factory=DetachedRuns, init=False)
    _slots: asyncio.Semaphore = field(init=False)
    _ticking: "asyncio.Task[None] | None" = field(default=None, init=False)

    def __post_init__(self) -> None:
        """As many slots as runs may go at once."""
        self._slots = asyncio.Semaphore(self.at_most)

    def start(self) -> None:
        """Wait for the first tick, and each after it."""
        self._ticking = asyncio.create_task(self._tick())

    def cancel_all(self) -> list["asyncio.Task[JsonValue] | asyncio.Task[None]"]:
        """Tick no more, and cancel every run; their tasks, to be awaited."""
        ticking, self._ticking = self._ticking, None
        if ticking is None:
            return []
        _ = ticking.cancel()
        return [ticking, *self.runs.cancel_all()]

    async def _tick(self) -> None:
        """A run per tick, until the schedule ends (a ``once``) or cannot go on (logged)."""
        spec = _spec(self.schedule)
        try:
            last = self._last()
            if last is None and next_fire(spec, datetime.now(UTC)) is None:
                logger.warning("[%s] its schedule's one moment has passed: no run", self.name)
                return
            async for moment in ticks(spec, last):
                self.persist(TICK_KEY, {"schedule": spec, "at": moment.isoformat()})
                run_id = uuid.uuid4().hex
                self.runs.start(run_id, self._in_turn(run_id))
        except Exception:
            logger.exception("[%s] its schedule stopped: no more runs from it", self.name)

    async def _in_turn(self, run_id: str) -> JsonValue:
        async with self._slots:
            return await self.run(run_id)

    def _last(self) -> datetime | None:
        """The last tick, if it was of this schedule."""
        kept = self.recall(TICK_KEY, None)
        if not isinstance(kept, dict):
            return None
        tick = cast("JsonObject", kept)
        if tick.get("schedule") != _spec(self.schedule):
            return None
        return datetime.fromisoformat(str(tick.get("at")))


def _spec(schedule: Schedule) -> JsonObject:
    """``schedule`` as wactorz takes it."""
    return cast("JsonObject", schedule.model_dump(exclude_none=True))


__all__ = ["TICK_KEY", "RunTimer", "schedule_refusals"]
