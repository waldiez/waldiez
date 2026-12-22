# SPDX-License-Identifier: Apache-2.0
"""The package copied into exported code: AG2's models, MCP servers, the terminal, the printer."""

import asyncio
import importlib
import io
import re
import sys
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, Self, cast

import pytest
from ag2.config import ModelConfig
from ag2.network.transitions import AgentTarget, FromSpeaker, Transition, TransitionGraph
from mcp.types import CallToolResult

from tests.ag2_scripted import scripted
from tests.conftest import put
from tests.flow_code import CODE, Code, imported
from tests.test_ag2 import doc
from tests.test_ag2_turns import CALLED_T
from tests.test_mcp import KB_SCRIPT, kb_url
from waldiez.export import export
from waldiez.export._workflow import servers, terminal
from waldiez.export._workflow.ag2.graph import Ends, Ids
from waldiez.export._workflow.ag2.models import MAX_TOKENS, NIM_URL, ModelError, model
from waldiez.export._workflow.ag2.runner import Conversation, Flow
from waldiez.export._workflow.parts import (
    MOST_NESTING,
    JsonObject,
    Participant,
    Question,
    Step,
    read_json,
)
from waldiez.export._workflow.replies import read_reply
from waldiez.export._workflow.servers import Server, ServerError
from waldiez.export._workflow.templates import json_equal, render_all, says
from waldiez.export._workflow.terminal import NoInputError, Terminal, main, read_input, show
from waldiez.export.code import WIDTH, Joined, Made, Negated, Raw, if_line, literal, source
from waldiez.flow.values import strict_json

if TYPE_CHECKING:
    from langchain_core.messages import AIMessage

    from waldiez.engine.engines import EngineName
    from waldiez.export._workflow.langgraph.graphs import Compiled

__all__ = ["kb_url"]  # its fixture

VARIABLES = (
    "LLM_PROVIDER",
    "LLM_MODEL",
    "LLM_API_KEY",
    "ANTHROPIC_API_KEY",
    "OPENAI_API_KEY",
    "OPENAI_URL",
    "GEMINI_API_KEY",
    "GOOGLE_API_KEY",
    "NIM_API_KEY",
    "NVIDIA_API_KEY",
    "OLLAMA_URL",
)


@pytest.fixture(name="code", params=CODE)
def _code(request: pytest.FixtureRequest) -> Code:
    """The code of each framework."""
    return Code(cast("EngineName", request.param))


class Asked(Protocol):
    """An exported agent, as AG2 and wactorz have it."""

    async def ask(self, message: str, /) -> object:
        """Its reply."""
        ...


# ── models ────────────────────────────────────────────────────────────────────


@pytest.fixture(name="env")
def _env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    """The environment with none of the models' variables."""
    for name in VARIABLES:
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


def settings(config: ModelConfig, *names: str) -> tuple[object, ...]:
    """Which config it is, and its settings of these names."""
    found = [cast("object", getattr(config, name)) for name in names]
    return (type(config).__name__, *found)


ANTHROPIC = ("model", "api_key", "max_tokens", "extra_body")
OPENAI = ("api_key", "base_url", "temperature", "max_completion_tokens")


def test_the_environments_model(env: pytest.MonkeyPatch) -> None:
    with pytest.raises(ModelError, match="no model is named for anthropic: set LLM_MODEL"):
        _ = model()
    env.setenv("LLM_MODEL", "claude-haiku-5-5")
    env.setenv("LLM_API_KEY", "shared")
    said = ("AnthropicConfig", "claude-haiku-5-5", "shared")
    assert settings(model(), *ANTHROPIC) == (*said, MAX_TOKENS, None)
    held = model(temperature=0.2, max_tokens=9)
    assert settings(held, *ANTHROPIC) == (*said, 9, {"temperature": 0.2})
    env.setenv("LLM_PROVIDER", "other")
    with pytest.raises(ModelError, match="LLM_PROVIDER is 'other', not anthropic"):
        _ = model()


def test_a_named_providers_model_has_its_own_key(env: pytest.MonkeyPatch) -> None:
    by = "OpenAICompletionsConfig"
    env.setenv("LLM_API_KEY", "anthropics")  # the system's provider's only
    assert settings(model("openai", "gpt-5"), "api_key") == (by, None)
    env.setenv("OPENAI_API_KEY", "o")
    env.setenv("OPENAI_URL", "http://own/v1")
    config = model("openai", "gpt-5", temperature=0.1, max_tokens=5)
    assert settings(config, *OPENAI) == (by, "o", "http://own/v1", 0.1, 5)
    env.setenv("NVIDIA_API_KEY", "n")
    config = model("nim", "x", max_tokens=5)
    assert settings(config, "api_key", "base_url", "max_tokens") == (by, "n", NIM_URL, 5)
    local = model("ollama", "x")
    assert settings(local, "api_key", "base_url") == (by, "ollama", "http://localhost:11434/v1")
    env.setenv("OLLAMA_URL", "http://box:1/")
    assert settings(model("ollama", "x"), "base_url") == (by, "http://box:1/v1")
    env.setenv("GOOGLE_API_KEY", "g")
    gemini = model("gemini", "g-1", temperature=0.3, max_tokens=7)
    names = ("api_key", "temperature", "max_output_tokens")
    assert settings(gemini, *names) == ("GeminiConfig", "g", 0.3, 7)


# ── MCP servers ───────────────────────────────────────────────────────────────


async def test_a_step_calls_its_servers_tool(
    kb_url: str,  # the fixture
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    command = tuple(KB_SCRIPT)
    monkeypatch.setenv("KB_TOKEN", "secret")
    given = Server("kb", command=command, env=("KB_TOKEN", "NOT_SET"), include=("token",))
    assert await given.call() == "secret"
    by_url = Server("kb", url=kb_url, include=("search_articles",))
    assert await by_url.call(query="bees") == {"hits": ["about bees"]}
    with pytest.raises(ServerError, match="broken"):
        _ = await Server("kb", url=kb_url, include=("broken",)).call()
    with pytest.raises(Exception, match=r"^All connection attempts failed"):  # in no group
        _ = await Server("kb", url="http://127.0.0.1:9/mcp", include=("any",)).call()


async def test_a_servers_result_with_no_text_is_its_structure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Structured:
        def __init__(self, _server: object) -> None:
            """A server at any address."""

        async def __aenter__(self) -> Self:
            return self

        async def __aexit__(self, *_exc: object) -> None:
            """Nothing to close."""

        async def call_tool(self, _name: str, _arguments: object) -> CallToolResult:
            return CallToolResult(content=[], structured_content={"n": 1})

    monkeypatch.setattr(servers, "Client", Structured)
    assert await Server("kb", url="http://kb", include=("count",)).call() == {"n": 1}


@pytest.mark.parametrize("by", ["url", "command"])
async def test_a_model_is_offered_a_servers_tools_and_is_routed_on_them(
    code: Code,
    by: str,
    kb_url: str,  # the fixture
    tmp_path: Path,
) -> None:
    raw = doc(CALLED_T)
    where: JsonObject = {"url": kb_url} if by == "url" else {"command": [*KB_SCRIPT]}
    included: JsonObject = {} if by == "url" else {"include": ["shout"]}
    put(raw, "tools", {"t": {"kind": "mcp", **where, **included}})
    put(raw, "participants.writer.tools", ["t"])
    run = scripted(raw, {"writer": [{"text": "", "calls": [["shout", {"text": "hi"}]]}, "said"]})
    events = await code.run(run, tmp_path / "out", {"text": "x"})
    assert events[-1]["reason"] == "looked"
    assert "HI" in str(run.llms["writer"].calls[1][-1]["content"])
    assert (run.llms["writer"].offered[0] == ["shout"]) is (by == "command")
    assert (tmp_path / "out" / "workflow" / "servers.py").is_file()


async def test_an_agent_calls_a_servers_tools_with_no_flow(
    code: Code,
    kb_url: str,  # the fixture
    tmp_path: Path,
) -> None:
    raw = doc(CALLED_T)
    put(raw, "tools", {"t": {"kind": "mcp", "url": kb_url}})
    put(raw, "participants.writer.tools", ["t"])
    run = scripted(raw, {"writer": [{"text": "", "calls": [["shout", {"text": "hi"}]]}, "said"]})
    folder = export(run.flow.to_json(), tmp_path / "out", engine=code.engine).folder
    with imported(folder, run.llms, code.engine):
        writer = cast("object", importlib.import_module("agents").writer)
        if code.engine == "langgraph":
            state = await cast("Compiled", writer).ainvoke({"messages": ["hello"]}, context=None)
            assert cast("list[AIMessage]", state["messages"])[-1].text == "said"
        else:
            reply = await cast("Asked", writer).ask("hello")
            assert getattr(reply, "body" if code.engine == "ag2" else "text") == "said"
    assert "HI" in str(run.llms["writer"].calls[1][-1]["content"])


async def test_a_function_participant_on_a_servers_tool(
    code: Code,
    kb_url: str,  # the fixture
    tmp_path: Path,
) -> None:
    raw = doc(CALLED_T)
    put(raw, "tools", {"t": {"kind": "mcp", "url": kb_url, "include": ["shout"]}})
    checker: JsonObject = {"kind": "function", "name": "Checker", "tool": "t"}
    put(raw, "participants.critic", {**checker, "args": {"text": "{last.text}"}})
    run = scripted(raw, {"writer": ["bees"]})
    events = await code.run(run, tmp_path / "out", {"text": "x"})
    assert events[-2]["result"] == "BEES"


# ── the terminal ──────────────────────────────────────────────────────────────


def _flow(schema: JsonObject | None = None) -> Flow:
    """A flow of no conversations, for what is done before a run and after."""
    none: dict[str, Conversation] = {}
    return Flow("Empty", none, (), {"said": "{input.text}"}, input_schema=schema)


TEXT: JsonObject = {
    "type": "object",
    "required": ["text"],
    "properties": {"text": {"type": "string"}},
}


def test_an_input_is_an_object_or_text_held_to_the_schema(monkeypatch: pytest.MonkeyPatch) -> None:
    assert read_input(None, None) == {}
    assert read_input(None, '{"n": 1}') == {"n": 1}
    assert read_input(TEXT, "bees") == {"text": "bees"}
    assert read_input(TEXT, "5") == {"text": "5"}
    monkeypatch.setattr(sys, "stdin", io.StringIO("typed\n"))
    assert read_input(TEXT, None) == {"text": "typed"}


@pytest.mark.parametrize(
    "text",
    [
        "[" * MOST_NESTING + "]" * MOST_NESTING,
        "[" * (MOST_NESTING + 1) + "]" * (MOST_NESTING + 1),
        '{"a": "\\"[[[" , "b": "' + "{" * 1000 + '"}',
        "NaN",
        "[1,]",
    ],
)
def test_json_is_read_as_the_format_reads_it(text: str) -> None:
    try:
        expected: object = strict_json(text)
    except ValueError as problem:
        with pytest.raises(ValueError, match=re.escape(str(problem))):
            _ = read_json(text)
    else:
        assert read_json(text) == expected


def test_json_nested_too_deep_is_no_crash() -> None:
    deep = '{"text": ' + "[" * 300 + "]" * 300 + "}"
    assert read_input(None, deep) == {"text": deep}
    assert read_reply({"type": "object"}, deep) == (
        None,
        [f"it is not JSON (it is nested too deep to be read (at most {MOST_NESTING} levels))"],
    )


async def test_a_person_answers_by_number_by_name_or_in_words(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "stdin", io.StringIO("\nfree words\nthree\n2\nYES\n"))
    term = Terminal()
    assert await term.ask(Question("Say?", (), "Writer: v1\nmore")) == "free words"
    choice = Question("Ok?", ("yes", "no"), "v1")
    assert [await term.ask(choice), await term.ask(choice)] == ["no", "yes"]
    for _ in range(2):  # the input has ended, for every question after
        with pytest.raises(NoInputError):
            _ = await term.ask(choice)
    out = capsys.readouterr().out
    assert "  > Writer: v1\n  > more\nSay?\nYour answer: Your answer: " in out
    assert "Ok?\n  1. yes\n  2. no\nPick 1 to 2, or a name: " in out


async def test_a_persons_time_runs_out_while_nothing_is_typed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Silent:
        def __iter__(self) -> "Silent":
            return self

        def __next__(self) -> str:
            time.sleep(0.3)
            raise StopIteration

    monkeypatch.setattr(sys, "stdin", Silent())
    with pytest.raises(TimeoutError):
        _ = await Terminal().ask(Question("Say?", (), "", timeout_s=0.05))
    await asyncio.sleep(0.4)  # the reader ends on this loop


def test_lines_typed_after_the_run_has_ended_are_dropped(monkeypatch: pytest.MonkeyPatch) -> None:
    class Late:
        """A line now, then one after the run's loop is closed."""

        def __init__(self) -> None:
            self.lines: list[str] = ["a\n", "b\n"]

        def __iter__(self) -> "Late":
            return self

        def __next__(self) -> str:
            if self.lines == []:
                raise StopIteration
            if len(self.lines) == 1:
                time.sleep(0.2)
            return self.lines.pop(0)

    broke: list[threading.ExceptHookArgs] = []
    monkeypatch.setattr(threading, "excepthook", broke.append)
    late = Late()
    monkeypatch.setattr(sys, "stdin", late)
    assert asyncio.run(Terminal().ask(Question("Say?", (), ""))) == "a"
    time.sleep(0.4)  # the reader reads the late line, and ends
    assert (late.lines, broke) == ([], [])


async def test_events_are_shown(capsys: pytest.CaptureFixture[str]) -> None:
    where: JsonObject = {"conversation": "c", "depth": 1}
    await show({"event": "turn", **where, "turn": 2, "speaker": "w", "text": "a\nb"})
    await show({"event": "end", **where, "reason": "max_turns", "outcome": "success"})
    await show({"event": "done", "reason": "r", "outcome": "success", "output": {"é": 1}})
    assert capsys.readouterr().out == (
        "  ── w (c, turn 2)\n  a\n  b\n"
        "  ── c ended: max_turns (success)\n"
        'done: success (r)\n{\n  "é": 1\n}\n'
    )


def test_main_exits_by_how_the_run_ends(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["run.py", "bees"])
    with pytest.raises(SystemExit) as ended:
        main(_flow())
    assert ended.value.code == 0
    assert '"said": "bees"' in capsys.readouterr().out
    monkeypatch.setattr(sys, "argv", ["run.py", '{"text": 5}'])
    with pytest.raises(SystemExit, match="Empty: InputError: the input does not fit"):
        main(_flow(TEXT))

    def refusing(ids: Ids) -> TransitionGraph:
        opening = Transition(FromSpeaker(ids.start), AgentTarget(ids["echo"]), priority=-1)
        refused = Ends("no", "failure")
        return TransitionGraph(ids.start, [opening], default_target=refused, max_turns=3)

    echo: dict[str, Participant] = {"echo": Step("Echo", literal, "echo", {"text": "hi"})}
    said = {"c": Conversation(participants=echo, message="hi", graph=refusing)}
    with pytest.raises(SystemExit) as ended:
        main(Flow("Refusing", said, ("c",), {}))
    assert ended.value.code == 1
    assert "done: failure (no)" in capsys.readouterr().out

    def stopped(_schema: JsonObject | None, _given: str | None) -> JsonObject:
        raise KeyboardInterrupt

    monkeypatch.setattr(terminal, "read_input", stopped)
    with pytest.raises(SystemExit, match="stopped"):
        main(_flow())


# ── templates, and the code printer ───────────────────────────────────────────


def test_values_are_rendered_and_compared_as_json() -> None:
    names: JsonObject = {"input": {"n": 1, "none": None}}
    assert render_all(["{input.n}", {"a": "n={input.n}{input.none}{x}"}, 5], names) == [
        1,
        {"a": "n=1"},
        5,
    ]
    assert json_equal([1, {"a": True}], [1.0, {"a": True}])
    assert not json_equal(1, True)  # noqa: FBT003  # the value compared
    assert not json_equal([1], [1, 2])
    assert not json_equal({"a": 1}, {"b": 1})
    assert says(" «Bye!» ", "bye", equals=True, case_sensitive=False)
    assert says("...", "", equals=True, case_sensitive=True)
    assert not says("Goodbye", "Bye", equals=False, case_sensitive=True)


def test_code_is_laid_out_in_lines_of_at_most_100_characters() -> None:
    assert literal('a "b" \u2028\x07') == r"""'a "b" \u2028\u0007'"""
    assert literal('it\'s "so"') == "'it\\'s \"so\"'"
    assert source((1,)) == "(1,)"
    assert source({"a": [True, None]}) == '{"a": [True, None]}'
    name = "n" * 110
    assert source(Raw(name)) == name
    assert source([Raw(name)]) == f"[\n    {name},\n]"
    assert source("w" * 110) == f'"{"w" * 110}"'  # one word: not cut
    long = source(Made("f", ("word " * 30,), {"left_out": None}))
    assert max(len(line) for line in long.splitlines()) <= WIDTH
    assert eval(long, {"f": str}) == "word " * 30  # noqa: S307  # what was just written


def test_conditions_are_laid_out_in_lines_of_at_most_100_characters() -> None:
    by, says_it = Raw('turn.by == "a"'), Made("turn.says", ("word " * 6,))
    either = Joined("or", (by, Negated(says_it)))
    short = Joined("and", (by, Negated(Joined("or", (by, by)))))
    assert if_line(short, 1) == f"if {by.code} and not ({by.code} or {by.code}):"
    long = if_line(Joined("and", (either, by, Negated(Joined("or", (says_it,) * 3)))), 1)
    assert long.splitlines()[:3] == [
        "if (",
        f"        ({by.code} or not turn.says({literal('word ' * 6)}))",
        f"        and {by.code}",
    ]
    assert long.splitlines()[3:5] == [
        "        and not (",
        f"            turn.says({literal('word ' * 6)})",
    ]
    call = if_line(Made("turn.says", ("word " * 20,)), 1)
    assert call == f"if turn.says(\n        {literal('word ' * 18)}"[:20] + call[20:]
    assert max(len(line) for line in f"{long}\n{call}".splitlines()) <= WIDTH


def test_what_a_run_reads_and_writes_is_utf8_on_any_code_page() -> None:
    piped = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
    console = io.TextIOWrapper(io.BytesIO(), encoding="UTF8")
    captured = io.StringIO()  # what a test or a notebook gives: left as it is
    terminal.in_utf8(piped, console, captured)
    _ = piped.write("── é")
    piped.flush()
    assert piped.buffer.getvalue() == "── é".encode()
    assert console.encoding == "UTF8"


def test_half_an_emoji_is_written_as_its_escape_and_the_input_is_read_as_it_is(
    tmp_path: Path,
) -> None:
    written = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
    (tmp_path / "in").touch()
    with (tmp_path / "in").open(encoding="cp1252") as read:
        terminal.in_utf8(read, written)
        assert (read.encoding, read.errors) == ("utf-8", "strict")
    _ = written.write("cut \ud83d")
    written.flush()
    assert written.buffer.getvalue() == rb"cut \ud83d"
