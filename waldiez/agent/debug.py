# SPDX-License-Identifier: Apache-2.0
"""A flow agent's debug runs going, and the two limits on them.

A debug run is held at each pause for as long as whoever debugs it says. One
left paused (its tab closed or reloaded) would be held until the agent stops,
with whatever it opened and any question it asked. Two limits keep that
bounded. Both are the deployment's, and 0 turns either off:

- a run held at one pause for longer than its hold limit is stopped
  (`DebugRun.held`), told as ``done`` with outcome ``stopped`` and the reason;
- an agent has at most its limit of debug runs going at once (`DebugRuns.full`).
"""

import asyncio
from collections.abc import Coroutine, Iterator, Mapping
from dataclasses import dataclass, field

from typing_extensions import override

from waldiez.engine.debug import Snapshot, Stepper


@dataclass
class DebugRun:
    """A debug run going: its stepper (step, go, pause, breakpoints) and its task."""

    stepper: Stepper
    #: Whether it replays a recorded run rather than calling anyone.
    replaying: bool = False
    #: The run itself, set once it is started.
    task: "asyncio.Task[None]" = field(init=False)
    #: Why it was stopped, as its ``done`` event says.
    stopped_why: str = field(default="stopped", init=False)
    _expiry: asyncio.TimerHandle | None = field(default=None, init=False, repr=False)

    def stop(self, why: str = "stopped") -> None:
        """Stop the run; its ``done`` event says ``why``."""
        self.stopped_why = why
        _ = self.task.cancel()

    def held(self, snapshot: Snapshot, hold_s: float) -> None:
        """The run is paused at ``snapshot``: stopped if still held there after ``hold_s``.

        Each pause replaces the last one's limit; 0 sets none.
        """
        self.disarm()
        if hold_s > 0:
            loop = asyncio.get_running_loop()
            self._expiry = loop.call_later(hold_s, self._expire, snapshot, hold_s)

    def disarm(self) -> None:
        """Set no limit on the pause the run is held at (it has ended, or paused again)."""
        if self._expiry is not None:
            self._expiry.cancel()
            self._expiry = None

    def _expire(self, snapshot: Snapshot, hold_s: float) -> None:
        self._expiry = None
        if self.stepper.paused is snapshot:
            self.stop(f"held at one pause for longer than {hold_s:g} s")


class DebugRuns(Mapping[str, DebugRun]):
    """An agent's debug runs going, by run id; each leaves when its task ends."""

    def __init__(self, limit: int) -> None:
        """At most ``limit`` runs going at once (0: no limit)."""
        #: How many runs may go at once; 0 for no limit.
        self.limit: int = limit
        self._going: dict[str, DebugRun] = {}

    @override
    def __getitem__(self, run_id: str) -> DebugRun:
        """The debug run ``run_id``."""
        return self._going[run_id]

    @override
    def __iter__(self) -> Iterator[str]:
        """The run ids going."""
        return iter(self._going)

    @override
    def __len__(self) -> int:
        """How many runs are going."""
        return len(self._going)

    @property
    def full(self) -> bool:
        """Whether another run would go past the limit."""
        return self.limit > 0 and len(self._going) >= self.limit

    def start(self, run_id: str, debug: DebugRun, run: Coroutine[object, object, None]) -> None:
        """Start ``run`` as the debug run ``run_id``."""
        debug.task = asyncio.create_task(run)
        self._going[run_id] = debug
        debug.task.add_done_callback(lambda _task: self._ended(run_id))

    def _ended(self, run_id: str) -> None:
        self._going.pop(run_id).disarm()  # its task's one done callback: always there


__all__ = ["DebugRun", "DebugRuns"]
