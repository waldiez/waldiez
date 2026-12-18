# SPDX-License-Identifier: Apache-2.0
"""A loop whose clock moves only while every task waits on a timer, straight to the next one.

Deadlines (``timeout_s``) run on the loop's clock. On the wall clock, a test of one races the
quick turns before it against a busy machine. Here no time passes while anything can run, and
when nothing can, the clock jumps to the next timer: deadlines run out in their order, whatever
the machine is doing, and a test's ``SLOW`` wait takes no real time.

While work the loop handed to a thread is going on (``run_in_executor``,
``asyncio.to_thread``), the clock stands still and the loop waits for it as any loop would.
Only work the loop knows nothing of (a socket of its own, a thread it did not start) would
be jumped past. Once the test is over, the clock stops jumping: closing the loop runs as it
would on any loop.
"""

import asyncio
import functools
import selectors
from collections.abc import Callable, Coroutine
from concurrent.futures import Executor
from typing import ParamSpec, TypeVar, cast

from typing_extensions import TypeVarTuple, override

P = ParamSpec("P")
R = TypeVar("R")
Ts = TypeVarTuple("Ts")


class _Jumping(selectors.DefaultSelector):
    """A selector that, instead of waiting for a timer, says how far it would have waited."""

    def __init__(self) -> None:
        super().__init__()
        #: How far the clock has jumped.
        self.now: float = 0.0
        #: How many pieces of work handed to threads are going on.
        self.working: int = 0

    @override
    def select(self, timeout: float | None = None) -> list[tuple[selectors.SelectorKey, int]]:
        ready = super().select(0)
        if ready != [] or (timeout is not None and timeout <= 0):
            return ready
        if timeout is None or self.working > 0:  # only something outside can wake it
            return super().select(timeout)
        self.now += timeout
        return []


class JumpingLoop(asyncio.SelectorEventLoop):
    """An event loop on `_Jumping`'s clock."""

    def __init__(self) -> None:
        """A loop whose clock starts at 0."""
        self._jumping: _Jumping = _Jumping()
        super().__init__(self._jumping)

    @override
    def time(self) -> float:
        return self._jumping.now

    @override
    def run_in_executor(
        self,
        executor: Executor | None,
        func: Callable[[*Ts], R],
        *args: *Ts,
    ) -> asyncio.Future[R]:
        handed = super().run_in_executor(executor, func, *args)
        self._jumping.working += 1
        handed.add_done_callback(self._done)
        return handed

    def _done(self, _handed: asyncio.Future[R]) -> None:
        self._jumping.working -= 1

    def stop_jumping(self) -> None:
        """The clock as still as a thread's work holds it, for good: for closing the loop.

        Closing joins the executor's threads in a thread the loop did not start, and from
        Python 3.12 against a ``timeout`` that a jump would run out at once.
        """
        self._jumping.working += 1


def on_a_jumping_clock(test: Callable[P, Coroutine[object, object, None]]) -> Callable[P, None]:
    """``test``, an async test, run on a `JumpingLoop` (its fixtures as they were)."""

    @functools.wraps(test)
    def jumping(*args: P.args, **kwargs: P.kwargs) -> None:
        with asyncio.Runner(loop_factory=JumpingLoop) as runner:
            try:
                runner.run(test(*args, **kwargs))
            finally:
                cast("JumpingLoop", runner.get_loop()).stop_jumping()

    return jumping


__all__ = ["JumpingLoop", "on_a_jumping_clock"]
