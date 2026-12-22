# SPDX-License-Identifier: Apache-2.0
"""`waldiez stdio`: an editor's runs and questions, over the process's input and output."""

import asyncio
import io
import json
import os
import re
import runpy
import subprocess
import sys
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import TYPE_CHECKING, BinaryIO, Self, cast

import pytest
from typing_extensions import override

from tests.conftest import put, read
from tests.test_agent import REVIEW
from waldiez import cli
from waldiez._version import __version__
from waldiez.edit.runs import Session
from waldiez.edit.stdio import serve
from waldiez.launch import Launch
from waldiez.tools.catalog import CachedCatalog, Catalog

if TYPE_CHECKING:
    from pydantic import JsonValue

    from waldiez.flow.model import JsonObject

SCRIPT = {"draft:": "Clean draft, done.", "Clean draft, done.": "APPROVED"}
Said = dict[str, "JsonValue"]

#: A tool's module that prints, and reads the input, itself and by a program it starts.
NOISY = """
import subprocess, sys
print("printed by the module", repr(sys.stdin.readline()))
code = "import sys; print('printed by its program', repr(sys.stdin.read()))"
subprocess.run([sys.executable, "-c", code], check=True)
def look(what: str) -> str:
    return what
"""


@pytest.fixture(autouse=True)
def fake_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_FAKE_SCRIPT", json.dumps(SCRIPT))


class Editor:
    """An editor beside a `serve` in this process, over two pipes; it leaves with its block."""

    def __init__(self, tools: CachedCatalog | None = None) -> None:
        """Start the serving, with ``tools`` for its catalog."""
        ours, self._write = os.pipe()  # pyright: ignore[reportUnannotatedClassAttribute]
        read_end, theirs = os.pipe()
        self._reads: BinaryIO = os.fdopen(ours, "rb")
        self._writes: BinaryIO = os.fdopen(theirs, "wb")
        self._heard: BinaryIO = os.fdopen(read_end, "rb")
        self._serving: asyncio.Task[None] = asyncio.create_task(
            serve(self._reads, self._writes, {}, Launch({}, llm="fake"), tools)
        )

    async def __aenter__(self) -> Self:
        """Once the serving says it is ready."""
        assert await self.hear() == {"ready": {"version": __version__, "python": sys.executable}}
        return self

    async def __aexit__(self, *_ended: object) -> None:
        """Leave, or a test that failed would wait for ever on the line being read."""
        if not self._serving.done():
            _ = await self.leave()

    def say(self, **message: object) -> None:
        self.raw(json.dumps(message).encode() + b"\n")

    def raw(self, line: bytes) -> None:
        _ = os.write(self._write, line)

    async def hear(self) -> Said:
        line = await asyncio.wait_for(asyncio.to_thread(self._heard.readline), 10)
        return cast("Said", json.loads(line))

    async def until(self, wanted: Callable[[Said], bool]) -> list[Said]:
        heard = [await self.hear()]
        while not wanted(heard[-1]):
            heard.append(await self.hear())
        return heard

    async def leave(self) -> list[Said]:
        """Close the input, as an editor that ends does; what was said until the serving ended."""
        os.close(self._write)
        await asyncio.wait_for(self._serving, 10)
        self._writes.close()
        with self._reads, self._heard:
            return [cast("Said", json.loads(line)) for line in self._heard]


def is_event(name: str, tab: str) -> Callable[[Said], bool]:
    def wanted(said: Said) -> bool:
        message = said.get("message")
        event = message.get("event") if isinstance(message, dict) else None
        return said.get("tab") == tab and isinstance(event, dict) and event["event"] == name

    return wanted


def a_run(**more: "JsonValue") -> Said:
    return {"type": "run", "doc": read(REVIEW), "input": "hi", **more}


async def test_two_tabs_run_beside_each_other_and_each_is_told_its_own(tmp_path: Path) -> None:
    async with Editor() as editor:
        editor.say(tab="held", folder=str(tmp_path), message=a_run(step=True))
        _ = await editor.until(is_event("paused", "held"))
        editor.say(tab="b", folder=str(tmp_path), message=a_run())
        heard = await editor.until(is_event("done", "b"))
        assert all(said["tab"] == "b" for said in heard)
        editor.say(tab="held", folder=str(tmp_path), message={"type": "go"})
        _ = await editor.until(is_event("done", "held"))


async def test_a_tab_closed_has_its_run_stopped_and_so_has_the_editors_end(tmp_path: Path) -> None:
    async with Editor() as editor:
        for name in ("a", "b"):
            editor.say(tab=name, folder=str(tmp_path), message=a_run(step=True))
            _ = await editor.until(is_event("paused", name))
        editor.say(tab="a", close=True)
        editor.say(tab="a", close=True)  # again: nothing left to close
        (*_, done) = await editor.until(is_event("done", "a"))
        assert '"stopped"' in json.dumps(done)
        said = await editor.leave()
        assert is_event("done", "b")(said[-1])
        assert '"stopped"' in json.dumps(said[-1])


async def test_runs_that_break_are_lost_and_the_tabs_next_message_starts_anew(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    async def broken(_session: Session, _text: str) -> None:
        raise RuntimeError

    async with Editor() as editor:
        with monkeypatch.context() as patched:
            patched.setattr(Session, "take", broken)
            editor.say(tab="a", folder=str(tmp_path), message=a_run())
            assert await editor.hear() == {"tab": "a", "lost": "RuntimeError"}
        assert "Traceback" in capsys.readouterr().err
        editor.say(tab="a", folder=str(tmp_path), message=a_run())
        _ = await editor.until(is_event("done", "a"))


async def test_what_is_asked_is_answered_by_its_id(tmp_path: Path) -> None:
    listings: list[int] = []

    async def listed() -> Catalog:
        listings.append(1)
        return Catalog([], [])

    async with Editor(CachedCatalog(listed)) as editor:

        async def ask(what: str, **more: object) -> "JsonValue":
            editor.say(id=what, ask=what, **more)
            said = await editor.hear()
            assert said["id"] == what
            return said.get("answer", {"error": said.get("error")})

        assert "policy" in cast("JsonObject", await ask("policy"))
        assert await ask("tools") == Catalog([], []).to_json()
        _ = await ask("tools")
        assert len(listings) == 1
        _ = await ask("tools", refresh=True)
        assert len(listings) == 2  # noqa: PLR2004  # listed again
        exported = cast("JsonObject", await ask("export", doc=read(REVIEW), folder=str(tmp_path)))
        assert "zip" in json.dumps(exported)
        notebook = await ask("notebook", doc=read(REVIEW), name="review.waldiez")
        assert isinstance(notebook, str)
        assert 'waldiez.start(\\"review.waldiez\\"' in notebook
        refused = cast("JsonObject", await ask("notebook", doc={}, name="empty.waldiez"))
        assert "not a flow" in str(refused["error"])
        assert await ask("export") == {"error": "not something to ask, or not all of it: 'export'"}


async def test_a_line_that_says_nothing_known_is_refused_and_the_next_is_taken() -> None:
    async with Editor() as editor:
        for line in (b"not json\n", b"\xff\n", b"[]\n"):
            editor.raw(line)
            assert await editor.hear() == {"error": "a line is a JSON object"}
        editor.say(tab="a", message={"type": "stop"})  # no folder
        assert "a tab's message with its folder" in str((await editor.hear())["error"])
        editor.say(id=1, ask="policy")
        assert (await editor.hear())["id"] == 1


async def test_an_editor_that_is_gone_is_told_nothing_more() -> None:
    class Gone(io.BytesIO):
        @override
        def flush(self) -> None:
            raise BrokenPipeError

    asked = io.BytesIO(b'{"id": 1, "ask": "policy"}\n')
    await serve(asked, Gone(), {}, Launch({}))


def test_the_command_keeps_its_input_and_output_for_the_editor(tmp_path: Path) -> None:
    """As VS Code starts it: what a tool's module prints and reads is not the editor's."""
    _ = (tmp_path / "noisy.py").write_text(NOISY)
    _ = (tmp_path / "json.py").write_text("raise RuntimeError('taken for the standard one')")
    doc = read(REVIEW)
    put(doc, "tools", {"look": {"kind": "module", "ref": "noisy:look"}})
    put(doc, "participants.writer.tools", ["look"])
    lines = [
        {
            "tab": "a",
            "folder": str(tmp_path),
            "message": {"type": "run", "doc": doc, "input": "hi"},
        },
        {"id": 1, "ask": "policy"},
    ]
    command = [sys.executable, "-P", "-m", "waldiez", "stdio", "--llm", "fake"]
    log = tmp_path / "log"
    # The process has files of ours at its ends, but for its input: a pipe, held open for the run.
    ours, theirs = os.pipe()
    with (
        log.open("wb") as errors,
        subprocess.Popen(  # noqa: S603  # this interpreter, on our own command
            command, cwd=tmp_path, stdin=ours, stdout=subprocess.PIPE, stderr=errors
        ) as process,
        os.fdopen(theirs, "wb") as asks,
    ):
        os.close(ours)
        asks.writelines(json.dumps(line).encode() + b"\n" for line in lines)
        asks.flush()
        assert process.stdout is not None
        heard: list[str] = []
        for line in cast("Iterable[bytes]", process.stdout):
            heard.append(line.decode())
            if re.search(r'"event": "done"|"refused"|"lost"', heard[-1]) is not None:
                break
        asks.close()
        assert process.wait(20) == 0
    assert '"success"' in heard[-1], heard
    assert any('"id": 1' in line for line in heard)
    logged = log.read_text()
    assert "printed by the module ''" in logged
    assert "printed by its program ''" in logged


def test_the_input_and_output_are_put_back(tmp_path: Path) -> None:
    asked, told = tmp_path / "asked", tmp_path / "told"
    _ = asked.write_bytes(b'{"id": 1, "ask": "policy"}\n')
    before = os.dup(0), os.dup(1)
    with asked.open("rb") as reads, told.open("wb") as writes:
        _ = os.dup2(reads.fileno(), 0), os.dup2(writes.fileno(), 1)
    try:
        cli.stdio.stdio()
        _ = os.write(1, b"after")
    finally:
        for fd, own in enumerate(before):
            _ = os.dup2(own, fd)
            os.close(own)
    ready, answered, after = told.read_bytes().split(b"\n")
    assert b"ready" in ready
    assert b'"answer"' in answered
    assert after == b"after"


def test_python_m_waldiez_is_the_command(monkeypatch: pytest.MonkeyPatch) -> None:
    ran: list[str] = []
    monkeypatch.setattr("waldiez.command.main", lambda: ran.append("main"))
    _ = runpy.run_module("waldiez", run_name="waldiez.__main__")
    assert ran == []  # imported, as the docs' tools do: nothing is run
    _ = runpy.run_module("waldiez", run_name="__main__")
    assert ran == ["main"]
