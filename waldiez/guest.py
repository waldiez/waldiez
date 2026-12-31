# SPDX-License-Identifier: Apache-2.0
"""A wactorz started for one run, which does not outlive the program that started it.

That program stops it, but may itself be killed first (``kill -9``, an
out-of-memory kill): its wactorz would go on answering messages with nobody
watching. So its standard input is a pipe that program holds and writes nothing
to: when it closes, the program is gone.
"""

import os
import runpy
import signal
import sys
import threading
import time
from collections.abc import Callable

#: The number a process has it under.
STANDARD_INPUT = 0
#: How long it has to stop in order before it is ended where it stands.
STOP_S = 20.0
#: Starts wactorz's own command (``python -m wactorz``) so, on the arguments after it.
AS_GUEST = "import sys; from waldiez.guest import as_guest; as_guest(sys.argv[1:])"


def as_guest(argv: list[str]) -> None:
    """Run ``python -m wactorz`` on ``argv`` for as long as who started it lives."""
    tied()
    sys.argv = ["wactorz", *argv]
    _ = runpy.run_module("wactorz", run_name="__main__", alter_sys=True)


def tied(
    held: int | None = None,
    kill: Callable[[int, int], None] = os.kill,
    leave: Callable[[int], object] = os._exit,
) -> None:
    """Stop this process once the pipe ``held`` closes: asked first, as SIGTERM asks.

    By default that pipe is its standard input, which is then an empty one: what this
    process starts would have the pipe too, and on Windows wait at it as this one does.
    """
    pipe = _taken_over(STANDARD_INPUT) if held is None else held

    def watch() -> None:
        while os.read(pipe, 1024) != b"":
            pass
        kill(os.getpid(), signal.SIGTERM)
        time.sleep(STOP_S)
        _ = leave(1)

    threading.Thread(target=watch, daemon=True).start()


def _taken_over(taken: int) -> int:
    """What ``taken`` is open on, under a number of this process's own; ``taken`` is left empty."""
    own = os.dup(taken)
    nothing = os.open(os.devnull, os.O_RDONLY)
    _ = os.dup2(nothing, taken)
    os.close(nothing)
    return own


__all__ = ["AS_GUEST", "STOP_S", "as_guest", "tied"]
