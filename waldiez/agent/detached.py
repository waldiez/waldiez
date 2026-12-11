# SPDX-License-Identifier: Apache-2.0
"""A flow agent's runs that nothing waits on, and the ones among them being stopped.

A run started by the runs route, or resumed after a restart, goes as a task of
its own. Two things end one early, and they differ in what is kept:

- the agent stopping cancels them all (`cancel_all`), and each keeps its record,
  to be resumed when the agent starts again;
- a stop asked of one run (`stop`) cancels it for good: it is marked first, so
  the run, seeing it is `stopping`, drops its record and says it stopped.
"""

import asyncio
from collections.abc import Coroutine, Iterator, Mapping

from pydantic import JsonValue
from typing_extensions import override


class DetachedRuns(Mapping[str, "asyncio.Task[JsonValue]"]):
    """The runs going that nothing waits on, by run id; each leaves when its task ends."""

    def __init__(self) -> None:
        """No runs going."""
        self._going: dict[str, asyncio.Task[JsonValue]] = {}
        self._stopping: set[str] = set()

    @override
    def __getitem__(self, run_id: str) -> "asyncio.Task[JsonValue]":
        """The task of run ``run_id``."""
        return self._going[run_id]

    @override
    def __iter__(self) -> Iterator[str]:
        """The run ids going."""
        return iter(self._going)

    @override
    def __len__(self) -> int:
        """How many runs are going."""
        return len(self._going)

    def start(self, run_id: str, run: Coroutine[object, object, JsonValue]) -> None:
        """Start ``run`` as the run ``run_id``."""
        task = asyncio.create_task(run)
        self._going[run_id] = task
        task.add_done_callback(lambda _task: self._ended(run_id))

    def stop(self, run_id: str) -> bool:
        """Stop the run ``run_id`` for good; whether it was one going."""
        task = self._going.get(run_id)
        if task is None:
            return False
        self._stopping.add(run_id)
        _ = task.cancel()
        return True

    def stopping(self, run_id: str) -> bool:
        """Whether the run ``run_id`` was asked to stop for good (not by the agent stopping)."""
        return run_id in self._stopping

    def cancel_all(self) -> list["asyncio.Task[JsonValue]"]:
        """Cancel every run going, each kept to resume; their tasks, to be awaited."""
        going = list(self._going.values())
        for task in going:
            _ = task.cancel()
        return going

    def _ended(self, run_id: str) -> None:
        _ = self._going.pop(run_id)  # its task's one done callback: always there
        self._stopping.discard(run_id)


__all__ = ["DetachedRuns"]
