# SPDX-License-Identifier: Apache-2.0
"""What ``waldiez edit``'s server does, for an editor that starts this process and holds its files.

VS Code's extension is one: it opens and saves the flows itself, and asks this
process, over its standard input and output, to run them and what else needs
Python. One JSON object a line, in UTF-8. The editor ends it by closing its
input: what still runs is stopped first.

The editor says:

- ``{"tab": "...", "folder": "...", "message": {...}}``: a message for the tab's runs, as the page
  of ``waldiez edit`` sends them (`waldiez.edit.runs`); ``folder``, where the flow's module tools
  are, is read with the tab's first;
- ``{"tab": "...", "close": true}``: the tab is closed: its run is stopped;
- ``{"id": 1, "ask": "...", ...}``: a question, one of `ASKS`:

  - ``policy``: the policy a flow runner here would judge by, or why it cannot be read;
  - ``tools``: this machine's tool catalog, listed again with ``"refresh": true``;
  - ``export``: ``doc`` exported as from ``folder``, zipped;
  - ``notebook``: the text of a notebook that runs ``doc``, kept beside it as ``name``.

This process says:

- ``{"ready": {"version": "...", "python": "..."}}``, first;
- ``{"tab": "...", "message": {...}}``: what the tab's runs say;
- ``{"tab": "...", "lost": "..."}``: the tab's runs broke, and why; its next message starts anew;
- ``{"id": 1, "answer": ...}`` or ``{"id": 1, "error": "..."}``: the answer, or why there is none;
- ``{"error": "..."}``: a line it could not take.
"""

import asyncio
import contextlib
import json
import os
import sys
import traceback
from collections.abc import Callable, Generator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import BinaryIO

from pydantic import JsonValue

from waldiez._version import __version__
from waldiez.export import zipped
from waldiez.flow import load
from waldiez.flow.model import JsonObject
from waldiez.flow.policy import policy_state
from waldiez.flow.values import strict_json
from waldiez.ipynb import notebook_text
from waldiez.launch import Launch
from waldiez.tools.catalog import CachedCatalog, catalog

from .runs import Session

#: What can be asked.
ASKS = ("policy", "tools", "export", "notebook")


@contextlib.contextmanager
def wire() -> Generator[tuple[BinaryIO, BinaryIO]]:
    """This process's input and output, kept for the editor alone.

    Tools print, and a wactorz started for a run inherits both: in their place
    those get an empty input, and the error output, which the editor shows as a log.
    """
    _ = sys.stdout.flush()
    kept = os.dup(0), os.dup(1)
    nothing = os.open(os.devnull, os.O_RDONLY)
    _ = os.dup2(nothing, 0)
    os.close(nothing)
    _ = os.dup2(2, 1)
    reads, writes = os.fdopen(os.dup(kept[0]), "rb"), os.fdopen(os.dup(kept[1]), "wb")
    try:
        # Python's own output too: to the error output it goes line by line, as it is printed.
        with contextlib.redirect_stdout(sys.stderr):
            yield reads, writes
    finally:
        with contextlib.suppress(OSError):  # the editor is gone: what it was not told, it is not
            writes.close()
        reads.close()
        for fd, own in enumerate(kept):
            _ = os.dup2(own, fd)
            os.close(own)


@dataclass
class Tab:
    """One tab's runs, its messages taken in their order; no other tab waits for them."""

    given: asyncio.Queue[JsonObject | None]
    #: Takes the messages until told None.
    taking: asyncio.Task[None]


@dataclass
class Serving:
    """The editor's tabs and questions, answered through ``say``."""

    say: Callable[[JsonObject], None]
    environ: Mapping[str, str]
    #: How runs start: the system model, and wactorz's settings for a run there.
    launch: Launch
    tools: CachedCatalog
    tabs: dict[str, Tab] = field(default_factory=dict[str, Tab])
    #: The questions being answered, and the closed tabs whose runs are stopping.
    busy: set[asyncio.Task[None]] = field(default_factory=set[asyncio.Task[None]])

    def take(self, line: bytes) -> None:
        """Act on one line from the editor."""
        try:
            said = strict_json(line.decode("utf-8"))
        except ValueError:
            said = None
        if not isinstance(said, dict):
            self.say({"error": "a line is a JSON object"})
            return
        tab, message, folder = said.get("tab"), said.get("message"), said.get("folder")
        if "ask" in said:
            self._keep(asyncio.create_task(self._answer(said)))
        elif isinstance(tab, str) and said.get("close") is True:
            self._close(tab)
        elif isinstance(tab, str) and isinstance(message, dict) and isinstance(folder, str):
            self._tab(tab, Path(folder)).given.put_nowait(message)
        else:
            self.say({"error": "a line is a tab's message with its folder, its close, or an ask"})

    async def close(self) -> None:
        """The editor is gone: every run is stopped."""
        for tab in list(self.tabs):
            self._close(tab)
        if self.busy != set():
            _ = await asyncio.wait(self.busy)

    def _keep(self, task: asyncio.Task[None]) -> None:
        self.busy.add(task)
        task.add_done_callback(self.busy.discard)

    def _tab(self, name: str, folder: Path) -> Tab:
        if name not in self.tabs:
            given: asyncio.Queue[JsonObject | None] = asyncio.Queue()
            self.tabs[name] = Tab(given, asyncio.create_task(self._run(name, folder, given)))
        return self.tabs[name]

    def _close(self, name: str) -> None:
        tab = self.tabs.pop(name, None)
        if tab is not None:
            tab.given.put_nowait(None)
            self._keep(tab.taking)

    async def _run(self, name: str, folder: Path, given: asyncio.Queue[JsonObject | None]) -> None:
        async def send(message: JsonObject) -> None:
            self.say({"tab": name, "message": message})

        session = Session(send, folder, self.launch)
        try:
            while (message := await given.get()) is not None:
                await session.take(json.dumps(message))
        except Exception as problem:  # noqa: BLE001  # said, as a socket that breaks is seen to
            traceback.print_exc()
            _ = self.tabs.pop(name, None)
            self.say({"tab": name, "lost": _words(problem)})
        finally:
            await session.close()

    async def _answer(self, asked: JsonObject) -> None:
        qid = asked.get("id")
        try:
            self.say({"id": qid, "answer": await self._asked(asked)})
        except Exception as problem:  # noqa: BLE001  # a flow refused, or a tool's module that broke
            self.say({"id": qid, "error": _words(problem)})

    async def _asked(self, asked: JsonObject) -> JsonValue:
        match asked:
            case {"ask": "policy"}:
                return policy_state(self.environ)
            case {"ask": "tools"}:
                return (await self.tools.get(refresh=asked.get("refresh") is True)).to_json()
            case {"ask": "export", "doc": dict(doc), "folder": str(folder)}:
                return (await asyncio.to_thread(zipped, doc, origin=Path(folder))).to_json()
            case {"ask": "notebook", "doc": dict(doc), "name": str(name)}:
                return notebook_text(load(doc).flow, name)
            case _:
                msg = f"not something to ask, or not all of it: {asked.get('ask')!r}"
                raise ValueError(msg)


def _words(problem: Exception) -> str:
    text = str(problem)
    return type(problem).__name__ if text == "" else text


async def serve(
    reads: BinaryIO,
    writes: BinaryIO,
    environ: Mapping[str, str],
    launch: Launch,
    tools: CachedCatalog | None = None,
) -> None:
    """Take the editor's lines from ``reads``, and answer on ``writes``, until ``reads`` ends."""

    def say(message: JsonObject) -> None:
        with contextlib.suppress(OSError):  # the editor is gone: its input ends too
            _ = writes.write(json.dumps(message).encode("ascii") + b"\n")
            writes.flush()

    listed = CachedCatalog(lambda: catalog(environ=environ)) if tools is None else tools
    serving = Serving(say, environ, launch, listed)
    say({"ready": {"version": __version__, "python": sys.executable}})
    try:
        while (line := await asyncio.to_thread(reads.readline)) != b"":
            serving.take(line)
    finally:
        await serving.close()


__all__ = ["ASKS", "Serving", "serve", "wire"]
