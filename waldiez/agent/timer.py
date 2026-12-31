# SPDX-License-Identifier: Apache-2.0
"""A flow agent's timer: a run for each tick of the flow's ``schedule``.

wactorz says when a schedule fires (`wactorz.schedules`), and the timer starts a
run at each tick, without waiting for it. A scheduled run takes one of the
agent's slots, as any run does, and waits for it when they are all taken. One
tick waits at most: another that comes meanwhile is skipped, and logged, so that
a run held for days is not followed by one for every tick it took. The agent
stopping keeps a run that waits, to be resumed as any run is.

The last tick is kept in the agent's state, so that a restart neither runs a
``once`` again nor starts an interval over. It counts for the schedule it was
of: another one starts afresh. A tick missed while nothing ran is not made up for.
"""

import asyncio
import logging
import uuid
from collections.abc import Callable, Coroutine
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import cast

from pydantic import JsonValue
from wactorz.schedules import ScheduleError, check_schedule, next_fire, ticks

from waldiez.flow import Problem
from waldiez.flow.model import JsonObject
from waldiez.flow.schedules import Schedule

from .detached import DetachedRuns
from .slots import Slots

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
    #: The slots of the agent's runs.
    slots: Slots
    run: Callable[[str], Coroutine[object, object, JsonValue]]
    recall: Callable[[str, object], object]
    persist: Callable[[str, object], None]
    #: The scheduled runs going, and the one waiting for a slot.
    runs: DetachedRuns = field(default_factory=DetachedRuns, init=False)
    _ticking: "asyncio.Task[None] | None" = field(default=None, init=False)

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
                if any(run_id not in self.slots.going for run_id in self.runs):
                    logger.warning("[%s] skipped a scheduled run: one waits already", self.name)
                    continue
                run_id = uuid.uuid4().hex
                self.runs.start(run_id, self.run(run_id))
        except Exception:
            logger.exception("[%s] its schedule stopped: no more runs from it", self.name)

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
