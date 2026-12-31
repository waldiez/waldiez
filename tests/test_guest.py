# SPDX-License-Identifier: Apache-2.0
"""A command told to stop, and the wactorz it started when it could not stop it itself."""

import asyncio
import os
import signal
import subprocess
import sys
import threading
from collections.abc import Callable
from types import FrameType

import pytest

import waldiez.guest
from tests.conftest import PATIENCE
from waldiez.cli.app import stopped_as_by_ctrl_c
from waldiez.guest import as_guest, tied


def test_it_stops_when_the_pipe_it_is_held_by_closes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(waldiez.guest, "STOP_S", 0)
    held, holding = os.pipe()
    told: list[tuple[int, int]] = []
    left = threading.Event()
    tied(held, lambda pid, how: told.append((pid, how)), lambda _code: left.set())
    _ = os.write(holding, b"not a word is taken")
    assert not left.wait(0.05)
    os.close(holding)
    assert left.wait(PATIENCE)  # it did not stop when asked
    os.close(held)
    assert told == [(os.getpid(), signal.SIGTERM)]


def test_what_it_starts_is_not_held_by_that_pipe(monkeypatch: pytest.MonkeyPatch) -> None:
    held, holding = os.pipe()
    monkeypatch.setattr(waldiez.guest, "STANDARD_INPUT", held)
    left = threading.Event()
    monkeypatch.setattr(waldiez.guest, "STOP_S", 0)
    tied(kill=lambda _pid, _how: None, leave=lambda _code: left.set())
    assert os.read(held, 1) == b""  # empty, while the pipe is still open
    assert not left.is_set()
    os.close(holding)
    assert left.wait(PATIENCE)
    os.close(held)


def test_a_program_so_started_ends_with_the_one_that_started_it() -> None:
    waits = "from waldiez.guest import tied; tied(); import time; print(flush=True); time.sleep(60)"
    with subprocess.Popen(  # noqa: S603  # this interpreter, on the line above
        [sys.executable, "-c", waits], stdin=subprocess.PIPE, stdout=subprocess.PIPE
    ) as started:
        assert started.stdin is not None
        assert started.stdout is not None
        assert started.stdout.read(1) != b""
        assert started.poll() is None
        started.stdin.close()
        assert started.wait(PATIENCE) != 0


def test_wactorzs_own_command_is_run_as_a_guest(monkeypatch: pytest.MonkeyPatch) -> None:
    ran: list[object] = []

    def run_module(name: str, *, run_name: str, alter_sys: bool) -> None:
        ran.append((name, run_name, alter_sys, list(sys.argv)))

    monkeypatch.setattr(waldiez.guest, "tied", lambda: ran.append("tied"))
    monkeypatch.setattr("runpy.run_module", run_module)
    monkeypatch.setattr(sys, "argv", ["-c"])
    as_guest(["--minimal"])
    assert ran == ["tied", ("wactorz", "__main__", True, ["wactorz", "--minimal"])]


@pytest.mark.skipif(sys.platform == "win32", reason="Windows ends a program without telling it")
@pytest.mark.parametrize("ctrl_c", [signal.default_int_handler, signal.SIG_IGN])
def test_a_command_told_to_end_stops_in_order_unless_it_was_to_ignore_it(
    ctrl_c: Callable[[int, FrameType | None], object] | signal.Handlers,
) -> None:
    before = signal.getsignal(signal.SIGINT)
    stopped: list[str] = []

    async def goes(one: signal.Signals) -> None:
        try:
            signal.raise_signal(one)
            _ = await asyncio.sleep(PATIENCE)
        finally:
            stopped.append(one.name)

    for one in (signal.SIGTERM, signal.SIGHUP):
        _ = signal.signal(signal.SIGINT, ctrl_c)  # ignored: put in the background by a script
        with pytest.raises(KeyboardInterrupt), stopped_as_by_ctrl_c():
            asyncio.run(goes(one))
        assert signal.getsignal(one) is signal.SIG_DFL
    _ = signal.signal(signal.SIGINT, before)
    assert stopped == ["SIGTERM", "SIGHUP"]
    _ = signal.signal(signal.SIGHUP, signal.SIG_IGN)
    try:
        with stopped_as_by_ctrl_c():
            signal.raise_signal(signal.SIGHUP)
    finally:
        _ = signal.signal(signal.SIGHUP, signal.SIG_DFL)
