# SPDX-License-Identifier: Apache-2.0
"""Exported code as a program uses it: run again and again, named freely, taken up, no key."""

import asyncio
import io
import json
import os
import subprocess
import sys
import threading
import time
from collections.abc import Generator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import TYPE_CHECKING, cast

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import BaseModel
from typing_extensions import override

from tests.ag2_scripted import Line, scripted
from tests.conftest import put
from tests.flow_code import CODE, Code
from tests.test_ag2 import doc
from tests.test_code import HOMES, ONE_TURN, with_count, written
from tests.test_langgraph_code import exported, graph_of, thread
from waldiez.export import export
from waldiez.export._workflow.keys import require
from waldiez.export._workflow.langgraph import in_order
from waldiez.export._workflow.langgraph.in_order import InOrder
from waldiez.export._workflow.langgraph.models import model
from waldiez.export._workflow.langgraph.runner import Flow as GraphFlow
from waldiez.export._workflow.langgraph.tools import tool
from waldiez.export._workflow.parts import Question
from waldiez.export._workflow.terminal import NoInputError, Terminal
from waldiez.export.errors import ExportError
from waldiez.export.hidden import hides, providers

if TYPE_CHECKING:
    from langchain_core.tools import BaseTool

    from waldiez.engine.engines import EngineName
    from waldiez.export._workflow.langgraph.runner import Model
    from waldiez.flow.model import JsonObject


@pytest.fixture(name="code", params=CODE)
def _code(request: pytest.FixtureRequest) -> Code:
    """The code of each framework."""
    return Code(cast("EngineName", request.param))


# ── run again ─────────────────────────────────────────────────────────────────


@pytest.fixture(name="keeps_open")
def _keeps_open() -> Generator[str]:
    """The address of an OpenAI-compatible server that keeps its connections open."""

    class Handler(BaseHTTPRequestHandler):
        protocol_version: str = "HTTP/1.1"

        def do_POST(self) -> None:
            _ = self.rfile.read(int(self.headers["Content-Length"]))
            message = {"role": "assistant", "content": "hello"}
            choice = {"index": 0, "finish_reason": "stop", "message": message}
            reply = {"id": "x", "object": "chat.completion", "created": 1, "model": "m"}
            data = json.dumps({**reply, "choices": [choice]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            _ = self.wfile.write(data)

        @override
        def log_message(self, format: str, *args: object) -> None:
            """Nothing on the terminal."""

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/v1"
    server.shutdown()
    server.server_close()


def test_a_langchain_model_is_asked_in_one_loop_after_another(
    keeps_open: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OPENAI_URL", keeps_open)
    monkeypatch.setenv("OPENAI_API_KEY", "k")
    chat = model("openai", "m")
    assert [asyncio.run(chat.ainvoke("hi")).text for _ in range(3)] == ["hello"] * 3


async def _answer(timeout_s: float | None = None) -> str:
    return await Terminal().ask(Question("Say?", (), "", timeout_s=timeout_s))


def test_each_run_has_the_lines_typed_for_it(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "stdin", io.StringIO("one\ntwo\nmine\nthree\n"))
    assert [asyncio.run(_answer()), asyncio.run(_answer())] == ["one", "two"]
    assert input() == "mine"  # the program's own, between two runs
    assert asyncio.run(_answer()) == "three"


async def test_two_who_are_asked_at_once_have_a_line_each(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "stdin", io.StringIO("a\nb\n"))
    assert sorted(await asyncio.gather(_answer(), _answer())) == ["a", "b"]


class Typed(io.StringIO):
    """Lines typed after a while."""

    @override
    def readline(self, size: int = -1, /) -> str:
        time.sleep(0.2)
        return super().readline(size)


async def test_a_line_typed_too_late_is_the_next_questions(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "stdin", Typed("late\n"))
    with pytest.raises(TimeoutError):
        _ = await _answer(0.02)
    assert await _answer() == "late"


def test_a_line_typed_after_the_run_has_ended_is_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    broke: list[threading.ExceptHookArgs] = []
    monkeypatch.setattr(threading, "excepthook", broke.append)
    monkeypatch.setattr(sys, "stdin", Typed("late\n"))
    with pytest.raises(TimeoutError):
        _ = asyncio.run(_answer(0.02))
    time.sleep(0.4)  # it is read with no loop to tell
    assert (asyncio.run(_answer()), broke) == ("late", [])


async def test_an_input_closed_has_ended(monkeypatch: pytest.MonkeyPatch) -> None:
    closed = io.StringIO("never read\n")
    closed.close()
    monkeypatch.setattr(sys, "stdin", closed)
    with pytest.raises(NoInputError):
        _ = await _answer()


# ── taken up ──────────────────────────────────────────────────────────────────


async def test_a_graph_taken_up_at_its_summary_summarises_what_was_said(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    raw = doc({"transitions": [], "default": {"kind": "round_robin"}}, max_turns=2)
    put(raw, "conversations.c.result", {"from": "summary", "summary": {"model": "judge"}})
    run = scripted(raw, {"writer": ["v1"], "critic": ["ok"]}, {"judge": ["short"]})
    shown: list[str] = []
    complete = GraphFlow.complete

    async def fails_once(self: GraphFlow, model: "Model", prompt: str, text: str) -> str:
        shown.append(text)
        if len(shown) == 1:
            msg = "too many requests"
            raise ConnectionError(msg)
        return await complete(self, model, prompt, text)

    monkeypatch.setattr(GraphFlow, "complete", fails_once)
    with exported(run, tmp_path / "out") as flow:
        graph = graph_of(flow, InMemorySaver())
        with pytest.raises(ConnectionError):
            _ = await graph.ainvoke({"input": {"text": "bees"}}, thread())
        gives = await graph.ainvoke(None, thread())
    assert (gives["outcome"], gives["reason"]) == ("success", "max_turns")
    assert shown[1] == shown[0]
    assert "v1" in shown[1]
    assert len(run.llms["writer"].calls) == 1  # nothing done is done again


# ── its tools ─────────────────────────────────────────────────────────────────


class Item(BaseModel):
    """What a tool returns."""

    a: int


async def test_a_langchain_tool_takes_any_name_and_tells_its_result_as_json() -> None:
    def every(config: int, callbacks: str, run_manager: bool) -> list[Item]:  # noqa: FBT001  # a tool's own
        """Take what LangChain keeps for itself.

        More on it.
        """
        return [Item(a=config)] if callbacks == "x" and run_manager else []

    async def later(n: int) -> dict[str, int]:
        return {"n": n}

    given: JsonObject = {"config": 1, "callbacks": "x", "run_manager": True}
    own: BaseTool = tool(every)
    assert own.description == "Take what LangChain keeps for itself."
    assert set(cast("dict[str, object]", own.args)) == set(given)
    assert await own.ainvoke(given) == '[{"a": 1}]'
    assert own.invoke({**given, "callbacks": "y"}) == "[]"
    assert await tool(later).ainvoke({"n": 2}) == '{"n": 2}'
    with pytest.raises(NotImplementedError, match="later is async"):
        _ = cast("object", tool(later).invoke({"n": 2}))


@pytest.mark.parametrize("name", ["calendar", "jsonschema"])
def test_a_tools_file_that_would_hide_a_module_the_code_needs_is_refused(
    code: Code, name: str, tmp_path: Path
) -> None:
    raw, files = with_count(name)
    origin = written(tmp_path / "flow", files)
    for as_agent in (False, True):
        with pytest.raises(ExportError, match=f"{name}.py, a module of its tools, would hide"):
            _ = export(raw, tmp_path / "out", origin=origin, engine=code.engine, agent=as_agent)
    assert not (tmp_path / "out").exists()


def test_the_packages_installed_are_read_again_only_once_one_is_added(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(sys, "path", [*sys.path, str(tmp_path), str(tmp_path / "gone")])
    assert providers() is providers()
    assert "fresh" not in providers()
    added = tmp_path / "fresh_pack-1.0.dist-info"
    added.mkdir()
    _ = (added / "METADATA").write_text("Metadata-Version: 2.1\nName: fresh-pack\nVersion: 1.0\n")
    _ = (added / "top_level.txt").write_text("fresh\n")
    os.utime(tmp_path, ns=(1, 1))  # a disk may keep times too coarse to tell the two apart
    assert providers()["fresh"] == ["fresh-pack"]


def test_a_name_hides_what_python_or_a_needed_package_has() -> None:
    assert hides("calendar", set())
    assert hides("referencing", {"jsonschema"})  # needed by what is needed
    assert not hides("referencing", {"no-such-package"})
    assert not hides("orders", {"jsonschema"})


async def test_tools_of_one_reply_are_called_in_turn_and_none_after_a_handoff(
    code: Code, tmp_path: Path
) -> None:
    text = """import asyncio
from pathlib import Path


async def note(q: str) -> str:
    log = Path(__file__).with_name("log.txt")
    with log.open("a") as f:
        _ = f.write(f"start {q}\\n")
    await asyncio.sleep(0.02)
    with log.open("a") as f:
        _ = f.write(f"end {q}\\n")
    return q
"""
    ends: JsonObject = {"kind": "terminate", "reason": "seen"}
    seen: JsonObject = {"kind": "from", "participant": "critic"}
    routing: JsonObject = {
        "transitions": [{"id": "seen", "when": seen, "then": ends}],
        "default": {"kind": "round_robin"},
    }
    raw = doc(routing)
    put(raw, "tools", {"t": {"kind": "module", "ref": "noting:note"}})
    put(raw, "participants.writer.tools", ["t"])
    put(raw, "participants.writer.handoffs", {"to": ["critic"]})
    origin = written(tmp_path / "flow", {"noting.py": text})
    lines: list[Line] = [
        {"text": "", "calls": [["t", {"q": "1"}], ["t", {"q": "2"}]]},
        {
            "text": "go",
            "calls": [
                ["handoff", {"to": "nobody"}],
                ["t", {"q": "3"}],
                ["handoff", {"to": "critic"}],
                ["t", {"q": "never"}],
            ],
        },
    ]
    _, events = await code.same_as_native(
        raw, tmp_path / "out", {"writer": lines, "critic": ["ok"]}, origin=origin
    )
    assert events[-1]["reason"] == "seen"
    wanted = "start 1\nend 1\nstart 2\nend 2\nstart 3\nend 3\n"
    assert (tmp_path / "out" / "log.txt").read_text("utf-8") == wanted
    assert (origin / "log.txt").read_text("utf-8") == wanted


async def _calls(order: list[str], come: list[str]) -> list[str]:
    """In which order the calls that ``come`` are made, of a reply that has ``order``."""
    calling, made = InOrder(), list[str]()
    calling.expect(order)

    async def call(name: str) -> None:
        async with calling.turn_of(name):
            made.append(name)
            await asyncio.sleep(0)
            assert made[-1] == name  # no other meanwhile

    _ = await asyncio.gather(*(call(name) for name in come))
    return made


async def test_calls_are_made_in_the_replys_order_whichever_comes_first(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert await _calls(["a", "b", "c"], ["c", "b", "a"]) == ["a", "b", "c"]
    assert await _calls([], ["b", "a"]) == ["b", "a"]  # taken up again: as they come
    monkeypatch.setattr(in_order, "LATE_S", 0.01)
    assert await _calls(["a", "b", "c"], ["c", "b"]) == ["b", "c"]  # one answered elsewhere


# ── its keys ──────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("env", "providers", "missing"),
    [
        ({}, ["ollama"], []),
        ({}, [""], ["anthropic"]),
        ({"LLM_API_KEY": "k"}, ["", "openai"], ["openai"]),
        ({"LLM_PROVIDER": "OpenAI", "LLM_API_KEY": "k"}, ["", "openai", "gemini"], ["gemini"]),
        ({"GOOGLE_API_KEY": "k", "NIM_API_KEY": ""}, ["gemini", "nim"], ["nim"]),
        ({"LLM_PROVIDER": "fake"}, ["", "openai"], []),
    ],
)
def test_the_keys_not_set_are_said_at_once(
    env: dict[str, str], providers: list[str], missing: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("LLM_PROVIDER", "LLM_API_KEY", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    for name in ("OPENAI_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "NVIDIA_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    if missing == []:
        require(*providers)
        return
    with pytest.raises(SystemExit) as ended:
        require(*providers)
    said = str(ended.value.code).splitlines()
    assert [line.partition("'")[0] for line in said[:-1]] == missing
    assert said[-1] == "Set it in .env, beside run.py: see .env.example."


def test_run_py_looks_for_every_models_key_before_anything_runs(code: Code, tmp_path: Path) -> None:
    raw = doc(ONE_TURN)
    put(raw, "models", {"j": {"provider": "gemini", "model": "g"}})
    put(raw, "participants.critic.model", "j")
    folder = export(raw, tmp_path / "out", engine=code.engine).folder
    _ = (folder / ".env").write_text("LLM_PROVIDER=ollama\nLLM_MODEL=m\nGEMINI_API_KEY=\n", "utf-8")
    ran = subprocess.run(  # noqa: S603  # the folder just written
        [sys.executable, str(folder / "run.py"), "bees"],
        capture_output=True,
        encoding="utf-8",
        env={k: v for k, v in os.environ.items() if k in HOMES},
        timeout=60,
        check=False,
    )
    assert (ran.returncode, ran.stdout) == (1, "")
    assert ran.stderr.startswith("gemini's key is not set (GEMINI_API_KEY or GOOGLE_API_KEY)\n")


@pytest.mark.parametrize("engine", ["ag2", "langgraph"])
def test_run_py_says_that_no_model_is_named(engine: "EngineName", tmp_path: Path) -> None:
    folder = export(doc(ONE_TURN), tmp_path / "out", engine=engine).folder
    _ = (folder / ".env").write_text("LLM_PROVIDER=openai\nOPENAI_API_KEY=x\nLLM_MODEL=\n", "utf-8")
    ran = subprocess.run(  # noqa: S603  # the folder just written
        [sys.executable, str(folder / "run.py"), "bees"],
        capture_output=True,
        encoding="utf-8",
        env={k: v for k, v in os.environ.items() if k in HOMES},
        timeout=60,
        check=False,
    )
    assert (ran.returncode, ran.stdout) == (1, "")
    said = "no model is named for openai: set LLM_MODEL, in .env or the environment\n"
    assert ran.stderr == said
