# SPDX-License-Identifier: Apache-2.0
"""Calling a tool's own code: a sync function in a thread, and what it returned as JSON."""

import asyncio
import contextvars
import json
import threading
from collections.abc import Callable
from contextlib import suppress
from typing import TypeVar, cast

from pydantic import JsonValue
from pydantic_core import to_jsonable_python

T = TypeVar("T")


async def in_a_thread(work: Callable[[], T]) -> T:
    """What ``work`` returns, done in a thread of its own.

    Not one of the loop's pool, which `asyncio.to_thread` takes and which looks up names
    too: a few functions that never return would leave none, and hold the program at its
    end. One that outlives the wait for it is let go.
    """
    loop = asyncio.get_running_loop()
    done: asyncio.Future[Callable[[], T]] = loop.create_future()
    context = contextvars.copy_context()

    def tell(outcome: Callable[[], T]) -> None:
        if not done.done():
            done.set_result(outcome)

    def run() -> None:
        outcome = _outcome(context, work)
        with suppress(RuntimeError):  # the loop has closed: nobody waits for it
            _ = loop.call_soon_threadsafe(tell, outcome)

    threading.Thread(target=run, name="waldiez-tool", daemon=True).start()
    return (await done)()


def _outcome(context: contextvars.Context, work: Callable[[], T]) -> Callable[[], T]:
    """What ``work`` came to: called, it returns that, or raises it."""
    try:
        value = context.run(work)
    except BaseException as problem:  # noqa: BLE001  # raised where it is waited for
        failed = problem

        def fail() -> T:
            raise failed

        return fail
    return lambda: value


def as_json(value: object) -> JsonValue:
    """``value`` as JSON; an exception of some kind when it is not, a NaN included."""
    made = cast("JsonValue", to_jsonable_python(value))
    _ = json.dumps(made, allow_nan=False)
    return made


__all__ = ["as_json", "in_a_thread"]
