# SPDX-License-Identifier: Apache-2.0
"""``waldiez export``: a folder of code, for each framework, that runs without waldiez."""

import ast
import json
import os
import shlex
import subprocess
import sys
import threading
import time
from collections.abc import Generator
from dataclasses import dataclass, field, replace
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import TYPE_CHECKING, cast

import pytest
from typer.testing import CliRunner
from typing_extensions import override
from wactorz import installed
from wactorz.config import CONFIG

import waldiez
from tests.ag2_scripted import scripted
from tests.conftest import BEGAN, HERE, SLOW, SLOW_S, obj, put, read
from tests.flow_code import CODE, Code
from tests.test_ag2 import PERSON, doc
from tests.test_agent import REVIEW
from waldiez.cli import app
from waldiez.export import ExportError, export
from waldiez.export.code_folder import AG2_VERSION
from waldiez.flow import FlowError
from waldiez.flow.model import JsonObject
from waldiez.tools.load import ENTRY_POINT_GROUP

if TYPE_CHECKING:
    from pydantic import JsonValue

    from waldiez.engine.engines import EngineName

EXAMPLES = HERE.parent / "examples"
#: Runs the script in its arguments as Python does, what the first names not installed.
WITHOUT = """
import runpy, sys, threading, time, traceback
from pathlib import Path

def watch(path, main=threading.get_ident()):
    # Where it is, now and then, for a run that is slow: close to a minute, once, on a Mac.
    # A gap between two times is spent in a library's own code, which lets no other run.
    started = time.monotonic()
    while True:
        time.sleep(5)
        stack = "".join(traceback.format_stack(sys._current_frames()[main])[-12:])
        with open(path, "a") as out:
            out.write(f"after {time.monotonic() - started:.0f}s\\n{stack}")

threading.Thread(target=watch, args=(sys.argv.pop(1),), daemon=True).start()
missing = sys.argv[1].split(",")

class Missing:
    def find_spec(self, name, path=None, target=None):
        if name.partition(".")[0] in missing:
            raise ModuleNotFoundError(name)

sys.meta_path.insert(0, Missing())
sys.argv = sys.argv[2:]
sys.path.insert(0, str(Path(sys.argv[0]).resolve().parent))
runpy.run_path(sys.argv[0], run_name="__main__")
"""
#: What a folder of each framework's code has to run without.
MISSING = {
    "ag2": "waldiez,wactorz,langgraph",
    "langgraph": "waldiez,wactorz,ag2",
    "wactorz": "waldiez,ag2,langgraph",
}
#: What makes an agent in each.
MAKES = {"ag2": "Agent", "langgraph": "create_agent", "wactorz": "Agent"}
COUNT = '''def count(text: str) -> dict[str, int]:
    """Count the words."""
    return {"words": len(text.split())}
'''
ONE_TURN: JsonObject = {"transitions": [], "default": {"kind": "terminate", "reason": "said"}}


@pytest.fixture(name="code", params=CODE)
def _code(request: pytest.FixtureRequest) -> Code:
    """The code of each framework."""
    return Code(cast("EngineName", request.param))


@dataclass
class Provider:
    """An OpenAI-compatible server giving its replies in turn, and what it was asked."""

    replies: list[JsonObject]
    asked: list[JsonObject] = field(default_factory=list[JsonObject])
    url: str = ""


@pytest.fixture(name="provider")
def _provider() -> Generator[Provider]:
    kept = Provider([])

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            body = self.rfile.read(int(self.headers["Content-Length"]))
            kept.asked.append(obj(cast("JsonValue", json.loads(body))))
            message = {"role": "assistant", **kept.replies[len(kept.asked) - 1]}
            choice = {"index": 0, "finish_reason": "stop", "message": message}
            usage = {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}
            reply = {"id": "x", "object": "chat.completion", "created": 1, "model": "m"}
            data = json.dumps({**reply, "choices": [choice], "usage": usage}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            _ = self.wfile.write(data)

        @override
        def log_message(self, format: str, *args: object) -> None:
            """Nothing on the terminal."""

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    kept.url = f"http://127.0.0.1:{server.server_port}/v1"
    yield kept
    server.shutdown()
    server.server_close()


def with_count(module: str = "tools", text: str = COUNT) -> tuple[JsonObject, dict[str, str]]:
    """A writer who counts with a module tool, and the module's file."""
    raw = doc(ONE_TURN)
    put(raw, "tools", {"count": {"kind": "module", "ref": f"{module}:count"}})
    put(raw, "participants.writer.tools", ["count"])
    return raw, {f"{module}.py": text}


def written(folder: Path, files: dict[str, str]) -> Path:
    """``folder`` with ``files`` in it."""
    for name, text in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        _ = path.write_text(text, "utf-8")
    return folder


#: What a run needs of the environment to find its programs and its home, on any system.
HOMES = frozenset({"PATH", "HOME", "SYSTEMROOT", "USERPROFILE", "HOMEDRIVE", "HOMEPATH"})


def run_py(
    folder: Path, provider: Provider, *args: str, typed: str = "", engine: str = "ag2"
) -> subprocess.CompletedProcess[str]:
    """``folder``'s run.py from elsewhere, with no waldiez, its model ``provider``'s."""
    lines = f"LLM_PROVIDER=openai\nLLM_MODEL=m\nLLM_API_KEY=k\nOPENAI_URL={provider.url}\n"
    _ = (folder / ".env").write_text(lines, "utf-8")
    kept = {k: v for k, v in os.environ.items() if k in HOMES}
    where = folder.parent / f"{folder.name}-where.txt"
    started = time.monotonic()
    try:
        return subprocess.run(  # noqa: S603  # this Python, on the folder just written
            [
                sys.executable,
                "-c",
                WITHOUT,
                str(where),
                MISSING[engine],
                str(folder / "run.py"),
                *args,
            ],
            capture_output=True,
            encoding="utf-8",  # what run.py writes, wherever it writes to
            input=typed,
            env=kept,
            cwd=folder.parent,
            timeout=55,  # before the test's own limit, so that where it was is said
            check=False,
        )
    finally:
        ended = time.monotonic()
        if ended - BEGAN[0] > SLOW_S:
            # No file: the time went before Python started, or after it ended.
            stacks = where.read_text("utf-8") if where.exists() else "(never seen running)"
            before, took = started - BEGAN[0], ended - started
            SLOW.append(f"{engine}'s run.py took {took:.0f}s, {before:.0f}s into it\n{stacks}")


def test_the_folder_runs_with_no_waldiez(code: Code, tmp_path: Path, provider: Provider) -> None:
    raw, files = with_count()
    put(raw, "participants.critic", {**PERSON, "options": ["fine", "bad"]})
    put(raw, "conversations.c.routing", {"transitions": [], "default": {"kind": "round_robin"}})
    put(raw, "conversations.c.max_turns", 2)
    done = export(raw, tmp_path / "out", origin=written(tmp_path, files), engine=code.engine)
    on_wactorz = code.engine == "wactorz"
    assert done.written == [
        "flow.waldiez",
        "agents.py",
        "flow.py",
        *(["agent.py"] if on_wactorz else []),
        "run.py",
        *(["langgraph.json"] if code.engine == "langgraph" else []),
        "requirements.txt",
        ".env.example",
        "README.md",
        "workflow",
        "tools.py",
    ]
    assert (done.module, done.here_command) == ("", "python run.py")
    start = "PYTHONPATH=. WACTORZ_AGENTS=agent:ag2_test wactorz --minimal --llm <provider>"
    assert done.run_command == (start if on_wactorz else "")
    called = {"name": "count", "arguments": '{"text": "two bees"}'}
    call: JsonValue = [{"id": "c1", "type": "function", "function": dict(called)}]
    provider.replies = [{"content": None, "tool_calls": call}, {"content": "two words"}]
    ran = run_py(done.folder, provider, "bees", typed="neither\n1\n", engine=code.engine)
    assert ran.stderr == ""
    assert ran.returncode == 0
    assert "── writer (c, turn 1)\ntwo words\n" in ran.stdout
    assert "  > Writer: two words\nYour turn as Pat.\n  1. fine\n  2. bad\n" in ran.stdout
    assert "done: success (max_turns)" in ran.stdout
    first, second = provider.asked
    assert first["messages"] == [
        {"role": "system", "content": "Write on bees."},
        {"role": "user", "content": "[start]: bees" if code.engine == "ag2" else "bees"},
    ]
    [offered] = cast("list[JsonObject]", first["tools"])
    function = obj(offered["function"])
    assert (function["name"], function["description"]) == ("count", "Count the words.")
    messages = cast("list[JsonObject]", second["messages"])
    assert messages[-1]["role"] == "tool"
    assert json.loads(str(messages[-1]["content"])) == {"words": 2}  # as JSON


def test_a_run_that_fails_or_breaks_exits_1_and_says_why(
    code: Code, tmp_path: Path, provider: Provider
) -> None:
    failed: JsonObject = {"kind": "terminate", "reason": "no", "outcome": "failure"}
    raw = doc({"transitions": [], "default": failed})
    folder = export(raw, tmp_path / "out", engine=code.engine).folder
    provider.replies = [{"content": "v1"}]
    ran = run_py(folder, provider, "bees", engine=code.engine)
    assert (ran.returncode, "done: failure (no)" in ran.stdout) == (1, True)
    broken = run_py(folder, Provider([], url="http://127.0.0.1:9/v1"), "bees", engine=code.engine)
    assert broken.returncode == 1
    assert "\nAG2 test: " in f"\n{broken.stderr}"
    lost = "OpenAIConnectionError" if code.engine == "langgraph" else "APIConnectionError"
    assert lost in broken.stderr
    assert "Traceback" not in broken.stderr


AS_AG2 = """
import asyncio
import sys
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).with_name(".env"))

from ag2 import Agent

import agents
from flow import FLOW, PARTICIPANTS
from workflow.speaking import Speaker


async def listen(event):
    if event["event"] == "turn":
        print(event["speaker"], event["text"])


async def main():
    assert type(agents.writer) is Agent
    print((await agents.writer.ask("How many?")).body)
    mine = Agent("Mine", "I am mine.", config=agents.writer.config)
    mine.prompt(lambda: "Always.")
    FLOW.conversations["c"].participants["writer"] = Speaker(mine)
    await FLOW.run({"text": "bees"}, listen)
    print((await agents.writer.ask("And now?")).body)


asyncio.run(main())
"""


def test_its_agents_are_ag2s_own_with_or_without_the_flow(
    tmp_path: Path, provider: Provider
) -> None:
    raw, files = with_count()
    put(raw, "participants.writer.prompt", "You count.")
    put(raw, "participants.writer.response_schema", {"type": "object", "properties": {}})
    origin = written(tmp_path, files)
    folder = export(raw, tmp_path / "out", origin=origin, engine="ag2").folder
    _ = written(folder, {"run.py": AS_AG2})  # a script of one's own
    call: JsonValue = [
        {
            "id": "c1",
            "type": "function",
            "function": {"name": "count", "arguments": '{"text": "a"}'},
        }
    ]
    provider.replies = [
        {"content": None, "tool_calls": call},
        {"content": '{"n": 1}'},
        {"content": "mine"},
        {"content": '{"n": 2}'},
    ]
    ran = run_py(folder, provider)
    assert (ran.stderr, ran.stdout) == ("", '{"n": 1}\nwriter mine\n{"n": 2}\n')
    alone, _, flowing, after = provider.asked
    told: JsonObject = {"role": "system", "content": "You count."}
    assert cast("list[JsonObject]", alone["messages"])[0] == told
    assert "response_format" in alone  # AG2 asks the model for its schema
    system = [m for m in cast("list[JsonObject]", flowing["messages"]) if m["role"] == "system"]
    assert "\n".join(str(m["content"]) for m in system).split() == ["I", "am", "mine.", "Always."]
    assert cast("list[JsonObject]", after["messages"])[0] == told  # the run left nothing on it


def test_an_agents_variable_is_a_name_python_takes(code: Code, tmp_path: Path) -> None:
    raw = doc(ONE_TURN)
    writer = obj(raw["participants"])["writer"]
    ids = ["a-b", "a_b", "class", "tool"]
    raw["participants"] = dict.fromkeys(ids, writer)
    put(raw, "conversations.c.participants", [*ids])
    put(raw, "conversations.c.start.speaker", "class")
    folder = export(raw, tmp_path / "out", engine=code.engine).folder
    agents = (folder / "agents.py").read_text("utf-8")
    made = f" = {MAKES[code.engine]}("
    found = [line.partition(made)[0] for line in agents.splitlines() if made in line]
    assert found == ["a_b", "a_b_", "class_", "tool_"]
    named = ', name="Writer"' if code.engine == "langgraph" else ""
    assert f'"class": Speaker(agents.class_{named})' in (folder / "flow.py").read_text("utf-8")


def test_a_flow_no_model_speaks_in(code: Code, tmp_path: Path) -> None:
    raw = doc(ONE_TURN)
    raw["participants"] = {"writer": PERSON, "critic": PERSON}
    folder = export(raw, tmp_path / "out", engine=code.engine).folder
    assert "no model speaks in it" in (folder / "README.md").read_text("utf-8")
    package = "langchain" if code.engine == "langgraph" else code.engine
    assert f"{package}>=" in (folder / "requirements.txt").read_text("utf-8")


def test_a_flow_named_with_braces_is_exported(code: Code, tmp_path: Path) -> None:
    raw = doc(ONE_TURN)
    raw["name"] = "Jokes {with braces} {0!r}"
    folder = export(raw, tmp_path / "out", engine=code.engine).folder
    assert '"""Jokes {with braces} {0!r}: its agents' in (folder / "agents.py").read_text("utf-8")


#: A flow's own example of its input: what a README's samples run it on.
GIVEN: JsonObject = {"text": "C:\\bees", "it's": [1, True, None]}


def test_the_readme_runs_the_flow_on_its_own_example(code: Code, tmp_path: Path) -> None:
    raw = doc(ONE_TURN)
    put(raw, "agent.input_schema", {"type": "object", "examples": [GIVEN]})
    folder = export(raw, tmp_path / "out", engine=code.engine).folder
    readme = (folder / "README.md").read_text("utf-8")
    line = next(text for text in readme.splitlines() if text.startswith("python run.py "))
    assert json.loads(shlex.split(line)[2]) == GIVEN
    script = ast.parse((folder / "run.py").read_text("utf-8"))
    assert f"\n    {line}\n" in str(ast.get_docstring(script, clean=False))
    calls = [
        node
        for block in readme.split("```python")[1:]
        for node in ast.walk(ast.parse(block.partition("```")[0]))
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr in {"run", "ainvoke"}
        and node.args != []
        and isinstance(node.args[0], ast.Dict)
    ]
    given = [cast("object", ast.literal_eval(call.args[0])) for call in calls]
    asked = [{"messages": [{"role": "user", "content": "Hello!"}]}]  # an agent's, not the flow's
    graph = [{"input": GIVEN}] if code.engine == "langgraph" else []
    assert [g for g in given if g not in asked] == [GIVEN, *graph]


# ── every example ─────────────────────────────────────────────────────────────


def _flows() -> list[Path]:
    return sorted(EXAMPLES.glob("*/*.waldiez"))


def _stem(path: Path) -> str:
    return path.stem


@pytest.mark.parametrize("path", _flows(), ids=_stem)
def test_an_example_is_code_laid_out_as_ruff_does(code: Code, path: Path, tmp_path: Path) -> None:
    if path.stem == "gardener" and code.engine != "wactorz":
        with pytest.raises(ExportError, match=r"asks wactorz agents \(greenhouse\).*--agent"):
            _ = export(path, tmp_path / "out", engine=code.engine)
        assert not (tmp_path / "out").exists()
        return
    done = export(path, tmp_path / "out", engine=code.engine)
    ruff = Path(sys.executable).with_name("ruff")
    own = [name for name in done.written if name in {"agents.py", "flow.py", "agent.py", "run.py"}]
    for command in (["format", "--check"], ["check", "--select", "F,E9,I"]):
        config = ["--isolated", "--line-length", "100", "--target-version", "py311"]
        ran = subprocess.run(  # noqa: S603  # ruff, on the files just written
            [ruff, *command, *config, *own],
            capture_output=True,
            text=True,
            check=False,
            cwd=done.folder,
        )
        assert ran.returncode == 0, ran.stdout + ran.stderr


# ── the tools' code ───────────────────────────────────────────────────────────


async def test_a_module_importing_another_is_imported_with_it(code: Code, tmp_path: Path) -> None:
    text = f"from .words import split\n\n\n{COUNT.replace('text.split()', 'split(text)')}"
    raw, files = with_count("agents_tools", text)
    put(raw, "tools.more", {"kind": "module", "ref": "more:count"})
    put(raw, "participants.critic.tools", ["more"])
    files["more.py"] = text
    files["words.py"] = "def split(text: str) -> list[str]:\n    return text.split()\n"
    origin = written(tmp_path / "flow", files)
    lines: JsonObject = {"text": "", "calls": [["count", {"text": "two bees"}]]}
    run = scripted(raw, {"writer": [lines, "done"]})
    events = await code.run(run, tmp_path / "out", {"text": "x"}, origin)
    assert events[-1]["outcome"] == "success"
    assert "2" in str(run.llms["writer"].calls[1][-1]["content"])
    agents = (tmp_path / "out" / "agents.py").read_text("utf-8")
    assert 'agents_tools_ = beside("agents_tools")\nmore_ = beside("more")\n' in agents
    assert (tmp_path / "out" / "words.py").is_file()


async def test_a_module_named_as_what_agents_py_uses(code: Code, tmp_path: Path) -> None:
    raw, files = with_count("model")
    origin = written(tmp_path / "flow", files)
    run = scripted(raw, {"writer": ["done"]})
    _ = await code.run(run, tmp_path / "out", {"text": "x"}, origin)
    assert "import model as model_\n" in (tmp_path / "out" / "agents.py").read_text("utf-8")


@pytest.mark.parametrize("name", ["agents", "flow", "run", "workflow"])
def test_a_module_named_as_one_of_the_folders_own_is_refused(
    code: Code, name: str, tmp_path: Path
) -> None:
    raw, files = with_count(name)
    origin = written(tmp_path, files)
    with pytest.raises(ExportError, match=f"a module named '{name}' would be the folder's own"):
        _ = export(raw, tmp_path / "out", origin=origin, engine=code.engine)
    raw, files = with_count("tools", f"from . import {name}\n\n\n{COUNT}")
    origin = written(tmp_path, {**files, f"{name}.py": ""})
    with pytest.raises(ExportError, match=f"its tools import: a module named '{name}' would be"):
        _ = export(raw, tmp_path / "out", origin=origin, engine=code.engine)


def test_a_module_that_imports_waldiez_brings_it_and_is_warned_of(
    code: Code, tmp_path: Path
) -> None:
    for n, line in enumerate(("from waldiez.tools import needs", "import waldiez.tools")):
        raw, files = with_count("tools", f"{line}\n\n\n{COUNT}")
        origin = written(tmp_path / str(n), files)
        done = export(raw, tmp_path / f"out{n}", origin=origin, engine=code.engine)
        requirements = (done.folder / "requirements.txt").read_text("utf-8")
        assert f"waldiez=={waldiez.__version__}\n" in requirements
        assert done.warnings == [
            "warning: tools.py imports waldiez, so requirements.txt asks for it"
        ]
        assert "asks for it; nothing else does" in (done.folder / "README.md").read_text("utf-8")


def test_a_registered_tool_is_imported_from_its_package(
    code: Code, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    raw = doc(ONE_TURN)
    put(raw, "tools", {"t": {"kind": "registered", "name": "look.up"}})
    put(raw, "participants.writer.tools", ["t"])
    with pytest.raises(FlowError, match=r"/tools/t/name: no tool 'look.up' is registered"):
        _ = export(raw, tmp_path / "out", engine=code.engine)
    info = {
        "METADATA": "Metadata-Version: 2.1\nName: looking\nVersion: 1.2\n",
        "entry_points.txt": f"[{ENTRY_POINT_GROUP}]\nlook.up = looking.words:count\n",
    }
    package = {f"looking-1.2.dist-info/{name}": text for name, text in info.items()}
    site = written(tmp_path / "site", {**package, "looking/words.py": COUNT})
    monkeypatch.syspath_prepend(site)  # pyright: ignore[reportUnknownMemberType]  # untyped there
    monkeypatch.setattr(installed, "CONFIG", replace(CONFIG, extensions_env="looking"))
    done = export(raw, tmp_path / "out", engine=code.engine)
    agents = (done.folder / "agents.py").read_text("utf-8")
    assert "import looking.words\n" in agents
    assert 'tool(looking.words.count, name="t")' in agents
    assert "looking==1.2\n" in (done.folder / "requirements.txt").read_text("utf-8")


# ── what it says ──────────────────────────────────────────────────────────────


def test_requirements_name_the_extras_and_the_flows_packages(tmp_path: Path) -> None:
    raw = doc(ONE_TURN)
    put(raw, "models", {"own": {"provider": "nim", "model": "n", "params": {"temperature": 0.5}}})
    put(raw, "participants.writer.model", "own")
    put(raw, "participants.critic.model", "own")
    put(raw, "agent.requires", {"packages": ["rich"]})
    done = export(raw, tmp_path / "named", engine="ag2")
    assert (done.folder / "requirements.txt").read_text("utf-8").splitlines()[1:] == [
        f"ag2[openai]{AG2_VERSION}",
        "jsonschema>=4.23",
        "python-dotenv>=1.0",
        "rich",
    ]
    assert "LLM_MODEL" not in (done.folder / ".env.example").read_text("utf-8")
    agents = (done.folder / "agents.py").read_text("utf-8")
    assert 'MODELS = {"own": model("nim", "n", temperature=0.5)}' in agents
    done = export(doc(ONE_TURN), tmp_path / "system", engine="ag2")
    assert f"ag2[anthropic]{AG2_VERSION}" in (done.folder / "requirements.txt").read_text("utf-8")
    assert "LLM_MODEL=\n" in (done.folder / ".env.example").read_text("utf-8")
    assert "LANGSMITH" not in (done.folder / ".env.example").read_text("utf-8")
    graph = export(doc(ONE_TURN), tmp_path / "graph", engine="langgraph").folder
    assert "\nLANGSMITH_TRACING=false\n" in (graph / ".env.example").read_text("utf-8")
    assert "It does not need waldiez." in (done.folder / "README.md").read_text("utf-8")


def test_a_model_of_the_flows_named_system_keeps_its_name(code: Code, tmp_path: Path) -> None:
    raw = doc(ONE_TURN)
    put(raw, "models", {"system": {"provider": "openai", "model": "gpt-5"}})
    put(raw, "participants.critic.model", "system")
    agents = (export(raw, tmp_path / "out", engine=code.engine).folder / "agents.py").read_text(
        "utf-8"
    )
    made = "Model" if code.engine == "wactorz" else "model"
    assert f'MODELS = {{"system_": {made}(), "system": {made}("openai", "gpt-5")}}' in agents


def test_conversations_whose_ids_read_alike_have_routes_of_their_own(
    code: Code, tmp_path: Path
) -> None:
    raw = doc(ONE_TURN)
    conversations = obj(raw["conversations"])
    raw["conversations"] = {"a-b": conversations["c"], "a_b": conversations["c"]}
    raw["agent"] = {"name": "x", "entry": "a-b", "then": ["a_b"]}
    flow = (export(raw, tmp_path / "out", engine=code.engine).folder / "flow.py").read_text("utf-8")
    name = "graph_of" if code.engine == "ag2" else "next_in"
    assert f"def {name}_a_b(" in flow
    assert f"def {name}_a_b_(" in flow


# ── the agent instead ─────────────────────────────────────────────────────────


def test_the_agent_is_written_only_when_asked_for(tmp_path: Path) -> None:
    done = export(REVIEW, tmp_path / "agent", engine="ag2", agent=True)
    assert done.module == "draft_review"
    assert "waldiez[ag2]==" in (done.folder / "requirements.txt").read_text("utf-8")
    with pytest.raises(ExportError, match="this is code: add --agent"):
        _ = export(REVIEW, tmp_path / "out", engine="ag2", module="mine")
    raw = read(REVIEW)
    put(raw, "tools", {"kb": {"kind": "mcp", "server": "kb"}})
    put(raw, "participants.writer.tools", ["kb"])
    with pytest.raises(ExportError, match="/tools/kb/server: 'kb' is a name in a wactorz"):
        _ = export(raw, tmp_path / "out", engine="ag2")


def test_waldiez_export_says_which_it_wrote(tmp_path: Path) -> None:
    command = ["export", str(REVIEW), "--engine", "ag2", "-o"]
    said = CliRunner().invoke(app, [*command, str(tmp_path / "code")]).output.splitlines()
    assert said[0] == f"{REVIEW}: exported to {tmp_path / 'code'}/ as AG2 code"
    assert said[-1] == "Run it here, from the folder: python run.py"
    said = CliRunner().invoke(app, [*command, str(tmp_path / "agent"), "--agent"]).output
    assert "as draft_review\n" in said
    assert "Run it on wactorz" in said


def test_it_is_exported_again_into_its_own_folder(code: Code, tmp_path: Path) -> None:
    raw, files = with_count()
    folder = export(
        raw, tmp_path / "out", origin=written(tmp_path, files), engine=code.engine
    ).folder
    again = export(folder / "flow.waldiez", folder, force=True)
    assert again.written[-1] == "tools.py"
    assert (folder / "tools.py").read_text("utf-8") == COUNT
