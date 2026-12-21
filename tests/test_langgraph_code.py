# SPDX-License-Identifier: Apache-2.0
"""Code on LangGraph: the flow as a graph that stops for its people, and its agents."""

import importlib
from collections.abc import AsyncIterator, Callable, Generator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, cast

import pytest
from langchain import agents as langchain_agents
from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.messages import AIMessage, AnyMessage, BaseMessage, ToolCall, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command, interrupt
from pydantic import BaseModel
from typing_extensions import override

from tests.ag2_scripted import Line, Scripts, scripted
from tests.conftest import obj, put
from tests.flow_code import Code, Told, imported
from tests.langchain_scripted import Chat
from tests.test_ag2 import PERSON, doc, turns
from tests.test_ag2_runs import calling, picking
from tests.test_mcp import kb_url
from tests.test_workflow import VARIABLES
from waldiez.export import export
from waldiez.export._workflow.langgraph.models import MAX_TOKENS, NIM_URL, ModelError, model
from waldiez.export._workflow.langgraph.speaking import Agent, InTurn, NoInTurnError, Speaker
from waldiez.export._workflow.langgraph.toolkits import MissingToolError, Toolkit
from waldiez.export._workflow.langgraph.tools import tool
from waldiez.export._workflow.parts import InputError
from waldiez.export._workflow.servers import Server
from waldiez.flow.model import JsonObject

if TYPE_CHECKING:
    from langchain_core.language_models import BaseChatModel
    from langchain_core.tools import BaseTool
    from pydantic import JsonValue

    from waldiez.export._workflow.langgraph.runner import Flow

__all__ = ["kb_url"]  # its fixture

CODE = Code("langgraph")
DONE: JsonObject = {"transitions": [], "default": {"kind": "terminate", "reason": "said"}}
TURNS: JsonObject = {"transitions": [], "default": {"kind": "round_robin"}}


class Graph(Protocol):
    """What is used of an exported flow's graph."""

    async def ainvoke(
        self, given: object, config: object = None, *, context: object = None
    ) -> dict[str, object]:
        """What it gives back, or where it stopped."""
        ...

    def astream(self, given: object, config: object, *, stream_mode: str) -> AsyncIterator[object]:
        """What it tells on a stream."""
        ...


#: LangChain's, whose own types leave parts unknown.
CREATE = cast("Callable[..., Agent]", getattr(langchain_agents, "create_agent"))  # noqa: B009  # as they would be told


@contextmanager
def exported(run: Scripts, folder: Path) -> Generator["Flow"]:
    """The flow of ``run`` as it is imported from its code in ``folder``."""
    if not folder.exists():
        _ = export(run.flow.to_json(), folder, engine="langgraph")
    with imported(folder, {**run.llms, **run.pickers}, "langgraph") as flow:
        yield cast("Flow", cast("object", flow))


def graph_of(flow: "Flow", saver: InMemorySaver) -> Graph:
    """Its graph, whose stops are kept by ``saver``."""
    return cast("Graph", cast("object", flow.graph(saver)))


def thread(name: str = "1") -> dict[str, object]:
    """The config of a run that can be taken up."""
    return {"configurable": {"thread_id": name}}


def asked(state: Mapping[str, object]) -> JsonObject:
    """What a stopped run asks."""
    [stopped] = cast("tuple[object]", state["__interrupt__"])
    return cast("JsonObject", getattr(stopped, "value"))  # noqa: B009  # untyped there


# ── the flow as a graph ───────────────────────────────────────────────────────


async def answered(
    run: Scripts, folder: Path, answers: list[str]
) -> tuple[list[JsonObject], dict[str, object]]:
    """What a run asks, stopped for each of ``answers``, and what it gives back.

    It is taken up each time by a flow imported anew, as another process would.
    """
    saver = InMemorySaver()
    questions: list[JsonObject] = []
    given: object = {"input": {"text": "bees"}}
    for answer in answers:
        with exported(run, folder) as flow:
            state = await graph_of(flow, saver).ainvoke(given, thread())
        questions.append(asked(state))
        given = Command(resume=answer)
    with exported(run, folder) as flow:
        return questions, await graph_of(flow, saver).ainvoke(given, thread())


async def same_when_stopped(
    raw: JsonObject, folder: Path, lines: dict[str, list[Line]], answers: list[str]
) -> list[JsonObject]:
    """``raw`` run stopping for each answer gives what it does when they are just asked."""
    own = scripted(raw, lines)
    events = await CODE.run(own, folder / "asked", {"text": "bees"})
    run = scripted(raw, lines)
    questions, gives = await answered(run, folder / "stopped", answers)
    assert {**gives, "event": "done"} == events[-1]
    for mid, script in run.llms.items():
        assert script.calls == own.llms[mid].calls  # none is asked twice
    return questions


async def test_a_run_stops_for_a_person_and_goes_on_elsewhere(tmp_path: Path) -> None:
    raw = doc(TURNS)
    put(raw, "participants.critic", {**PERSON, "prompt": "After {last.text}?"})
    put(raw, "agent.output", {"said": "{result}", "of": "{input.text}"})
    lines: dict[str, list[Line]] = {"writer": ["v1", "v2"], "critic": ["shorter", "good"]}
    questions = await same_when_stopped(raw, tmp_path, lines, ["shorter", "good"])
    first: JsonObject = {"question": "After v1?", "context": "Writer: v1"}
    assert questions == [first, {"question": "After v2?", "context": "Writer: v2"}]


async def test_a_run_stops_inside_a_sub_conversation(tmp_path: Path) -> None:
    raw = calling({"kind": "conversation", "conversation": "d", "writes": "check"})
    put(raw, "participants.critic", PERSON)
    put(raw, "conversations.d.start.speaker", "writer")
    put(raw, "conversations.d.participants", ["writer", "critic"])
    put(raw, "conversations.d.routing", TURNS)
    put(raw, "conversations.d.max_turns", 4)
    put(raw, "conversations.c.max_turns", 2)
    lines: dict[str, list[Line]] = {
        "writer": [f"v{n}" for n in range(9)],
        "critic": ["a", "b", "c", "d"],
    }
    questions = await same_when_stopped(raw, tmp_path, lines, ["a", "b", "c", "d"])
    assert [q["context"] for q in questions] == [f"Writer: v{n}" for n in (1, 2, 4, 5)]


async def test_a_run_stops_for_a_pick_after_the_conversation_before_it(tmp_path: Path) -> None:
    """The route is asked again for it, and what it sets in the context is set once."""
    raw = picking({"participant": "pat"})
    choose = obj(raw["conversations"])
    pick = obj(obj(choose["c"])["routing"])["default"]
    then: JsonObject = {"kind": "conversation", "conversation": "d", "writes": "check"}
    raw["conversations"] = {**choose, **obj(calling(then)["conversations"])}
    c = "conversations.c"
    put(raw, f"{c}.context", {"n": "x"})
    put(raw, f"{c}.participants", ["writer", "critic", "pat"])
    put(raw, f"{c}.routing.default", {**then, "return_to": pick})
    put(
        raw,
        f"{c}.routing.transitions",
        [
            {
                "id": "again",
                "when": {"kind": "from", "participant": "writer"},
                "set": {"n": "{context.n}x"},
                "then": {**then, "return_to": pick},
            },
            {
                "id": "done",
                "when": {"kind": "from", "participant": "critic"},
                "then": {"kind": "terminate", "reason": "done"},
            },
        ],
    )
    put(raw, "agent.output", {"text": "{result}"})
    for unused in ("fn", "desk"):
        del obj(raw["participants"])[unused]
    del raw["tools"]
    lines: dict[str, list[Line]] = {
        "writer": ["v1", "v2"],
        "critic": ["ok", "fine", "bye"],
        "pat": ["Writer", "Critic"],
    }
    questions = await same_when_stopped(raw, tmp_path, lines, ["Writer", "Critic"])
    assert [q["options"] for q in questions] == [["Writer", "Critic"]] * 2
    run = scripted(raw, lines)
    events = await CODE.run(run, tmp_path / "events", {"text": "x"})
    assert obj(events[-2]["context"])["n"] == "xxx"


async def test_an_answer_that_is_none_of_the_options_is_asked_for_again(tmp_path: Path) -> None:
    raw = doc(TURNS, max_turns=2)
    put(raw, "participants.critic", {**PERSON, "options": ["ok", "no"]})
    run = scripted(raw, {"writer": ["v1"]})
    questions, gives = await answered(run, tmp_path / "out", ["maybe", "ok"])
    assert (questions[0]["options"], "problem" in questions[0]) == (["ok", "no"], False)
    assert questions[1]["problem"] == "'maybe' is no answer to it"
    assert gives["outcome"] == "success"
    assert len(run.llms["writer"].calls) == 1


async def test_what_happens_is_told_on_the_custom_stream(tmp_path: Path) -> None:
    raw = calling({"kind": "conversation", "conversation": "d"}, max_turns=2)
    raw["agent"] = {"name": "x", "entry": "d", "then": ["c"], "max_run_turns": 3}
    lines: dict[str, list[Line]] = {"writer": ["v1"], "critic": ["ok"]}
    events = await CODE.run(scripted(raw, lines), tmp_path / "out", {"text": "bees"})
    with exported(scripted(raw, lines), tmp_path / "out") as flow:
        graph = graph_of(flow, InMemorySaver())
        for _ in range(2):  # a thread's second run starts afresh
            given = {"input": {"text": "bees"}}
            told = [said async for said in graph.astream(given, thread(), stream_mode="custom")]
            assert told == events


def test_its_server_can_tell_what_it_takes_and_gives(tmp_path: Path) -> None:
    """Studio draws its form from this, on each Python: the input as the flow's schema has it."""
    raw = doc(DONE)
    text: JsonObject = {"type": "string", "description": "What to write about."}
    schema: JsonObject = {"type": "object", "required": ["text"], "properties": {"text": text}}
    put(raw, "agent.input_schema", schema)
    with exported(scripted(raw, {}), tmp_path / "out") as flow:
        graph = flow.graph()
        takes, gives = graph.get_input_jsonschema(), graph.get_output_jsonschema()
    assert takes["title"] == "Given"
    assert cast("JsonObject", takes["properties"])["input"] == {**schema, "title": "Input"}
    told = cast("JsonObject", gives["properties"])
    assert [*told] == ["output", "outcome", "conversation", "reason"]


@pytest.mark.parametrize(
    "schema",
    [None, {"$defs": {"t": {"type": "string"}}, "properties": {"text": {"$ref": "#/$defs/t"}}}],
    ids=["none", "with refs"],
)
def test_an_input_its_server_cannot_show_as_it_is_is_an_object(
    tmp_path: Path, schema: JsonObject | None
) -> None:
    raw = doc(DONE)  # with no input_schema
    if schema is not None:
        put(raw, "agent.input_schema", schema)
    with exported(scripted(raw, {}), tmp_path / "out") as flow:
        takes = flow.graph().get_input_jsonschema()
    told = cast("JsonObject", cast("JsonObject", takes["properties"])["input"])
    assert told["type"] == "object"
    assert "properties" not in told


async def test_a_server_s_context_of_its_own_is_no_listener(tmp_path: Path) -> None:
    """``langgraph dev`` gives each run a context of its own: the run's ids, a dict."""
    run = scripted(doc(DONE), {"writer": ["v1"]})
    with exported(run, tmp_path / "out") as flow:
        graph = graph_of(flow, InMemorySaver())
        gives = await graph.ainvoke(
            {"input": {"text": "bees"}}, thread(), context={"thread_id": "1", "graph_id": "x"}
        )
    assert gives["outcome"] == "success"


async def test_its_input_is_held_to_the_schema(tmp_path: Path) -> None:
    raw = doc(DONE)
    put(raw, "agent.input_schema", {"type": "object", "required": ["text"]})
    with exported(scripted(raw, {}), tmp_path / "out") as flow:
        with pytest.raises(InputError, match="'text' is a required property"):
            _ = await flow.run({})
        with pytest.raises(InputError, match="'text' is a required property"):
            _ = await cast("Graph", importlib.import_module("flow").GRAPH).ainvoke({"input": {}})


async def test_ids_that_the_graphs_keep_are_nodes_all_the_same(tmp_path: Path) -> None:
    raw = doc(DONE)
    people, talks = obj(raw["participants"]), obj(raw["conversations"])
    raw["participants"] = {"said": people["writer"], "said_": people["critic"]}
    put(raw, "conversations.c.participants", ["said", "said_"])
    put(raw, "conversations.c.start.speaker", "said")
    put(raw, "conversations.c.routing", TURNS)
    raw["conversations"] = {"output": talks["c"], "output_": talks["c"]}
    raw["agent"] = {"name": "x", "entry": "output", "then": ["output_"]}
    lines: dict[str, list[Line]] = {"said": ["v1"], "said_": ["ok"]}
    _, events = await CODE.same_as_native(raw, tmp_path / "out", lines)
    assert turns(events) == [("said", "v1"), ("said_", "ok")] * 4


# ── its agents ────────────────────────────────────────────────────────────────


def count(text: str) -> dict[str, int]:
    """Count the words."""
    return {"words": len(text.split())}


def made(
    lines: list[Line], *tools: "BaseTool", name: str = "mine", **more: object
) -> tuple[Chat, Agent]:
    """An agent as ``agents.py`` has them, and its model."""
    chat = Chat(script=scripted(doc(DONE), {"writer": lines}).llms["writer"])
    own = {"middleware": [InTurn()], "system_prompt": "On {last.text}.", "name": name}
    given: dict[str, object] = {**own, **more}
    make = CREATE
    return chat, make(chat, [*tools], **given)


def messages(state: Mapping[str, object]) -> list[AnyMessage]:
    """The messages an agent ends with."""
    return cast("list[AnyMessage]", state["messages"])


async def test_an_agent_is_langchains_own_with_no_flow() -> None:
    call: Line = {"text": "", "calls": [["count", {"text": "a b"}]]}
    chat, agent = made([call, "two"], tool(count))
    said = messages(await agent.ainvoke({"messages": ["how many?"]}))
    assert [m.type for m in said] == ["human", "ai", "tool", "ai"]
    assert (str(said[2].text), str(said[3].text)) == ('{"words": 2}', "two")
    assert chat.script.prompts == ["On {last.text}."] * 2  # as it is written


def test_an_agent_is_asked_with_invoke_too() -> None:
    class Plain(Chat):
        """A model asked out of a loop."""

        @override
        def _generate(
            self,
            messages: list[BaseMessage],
            stop: list[str] | None = None,
            run_manager: CallbackManagerForLLMRun | None = None,
            **kwargs: object,
        ) -> ChatResult:
            call = ToolCall(name="count", args={"text": "a"}, id="1", type="tool_call")
            counted = any(isinstance(m, ToolMessage) for m in messages)
            said = AIMessage("one") if counted else AIMessage("", tool_calls=[call])
            return ChatResult(generations=[ChatGeneration(message=said)])

    script = scripted(doc(DONE), {}).llms["writer"]
    agent = CREATE(
        Plain(script=script), [tool(count)], system_prompt="Count.", middleware=[InTurn()]
    )
    invoke = cast("Callable[[object], Mapping[str, object]]", getattr(agent, "invoke"))  # noqa: B009  # it is not in `Agent`
    state = invoke({"messages": ["how many?"]})
    assert str(messages(state)[-1].text) == "one"


async def test_an_agent_of_ones_own_takes_turns(tmp_path: Path) -> None:
    raw = doc(DONE)
    put(raw, "participants.writer.handoffs", {"to": ["critic"]})
    chat, agent = made(["mine"], middleware=[], name="Mine")
    told = Told()
    with exported(scripted(raw, {}), tmp_path / "out") as flow:
        people = cast("dict[str, object]", flow.conversations["c"].participants)
        people["writer"] = Speaker(agent)
        _ = await flow.run({"text": "bees"}, told.listen)
        people["writer"] = Speaker(agent, handoffs=("critic",))
        with pytest.raises(NoInTurnError, match=r"Mine hands off.*middleware=\[InTurn\(\)\]"):
            _ = await flow.run({"text": "bees"})
    assert turns(told.events) == [("writer", "mine")]
    assert chat.script.prompts == ["On {last.text}."] * 2


async def test_an_agents_own_schema_may_be_a_model_of_pydantics() -> None:
    class Found(BaseModel):
        """What was found."""

        n: int

    chat, agent = made(['{"n": 2}'], response_format=Found)
    taken = await Speaker(agent).speak([{"role": "user", "content": "x"}], {"last": {"text": "y"}})
    assert taken.value == {"n": 2}
    assert chat.script.prompts[0].startswith("On y.\n\nYour reply is one JSON object")


async def test_a_model_may_call_tools_again_once_told_what_is_wrong() -> None:
    """Its rounds of tools are counted from there, and it may have no prompt."""
    call: Line = {"text": "", "calls": [["count", {"text": "a"}]]}
    schema: JsonObject = {"type": "object", "required": ["n"]}
    lines: list[Line] = [call, "{}", call, '{"n": 1}']
    chat, agent = made(lines, tool(count), response_format=schema, system_prompt=None)
    taken = await Speaker(agent).speak([{"role": "user", "content": "x"}], {})
    assert (taken.value, taken.tools) == ({"n": 1}, ("count",))
    assert chat.script.prompts[0].startswith("Your reply is one JSON object")
    told = [m["role"] for m in chat.script.calls[-1]]
    assert told == ["user", "assistant", "tool", "assistant", "user", "assistant", "tool"]


async def test_the_tools_called_before_a_handoff_run_and_none_after_it(tmp_path: Path) -> None:
    ran: list[str] = []

    def note(text: str) -> str:
        """Note it."""
        ran.append(text)
        return text

    raw = doc(DONE)
    put(raw, "participants.writer.handoffs", {"to": ["critic"]})
    before: JsonValue = ["note", {"text": "before"}]
    after: JsonValue = ["note", {"text": "after"}]
    away: JsonValue = ["handoff", {"to": "critic"}]
    line: Line = {"text": "over to you", "calls": [before, away, after]}
    chat, agent = made([line], tool(note))
    told = Told()
    with exported(scripted(raw, {"critic": ["ok"]}), tmp_path / "out") as flow:
        people = cast("dict[str, object]", flow.conversations["c"].participants)
        people["writer"] = Speaker(agent, name="Writer", handoffs=("critic",))
        _ = await flow.run({"text": "bees"}, told.listen)
    assert (ran, len(chat.script.prompts)) == (["before"], 1)
    assert turns(told.events) == [("writer", "over to you"), ("critic", "ok")]


async def test_a_tool_may_ask_a_person_too(tmp_path: Path) -> None:
    def approve(what: str) -> str:
        """Ask for approval."""
        return f"{what}: {interrupt({'question': what})}"

    async def broken() -> str:
        """Break."""
        raise LookupError

    lines: list[Line] = [
        {"text": "", "calls": [["broken", {}]]},
        {"text": "", "calls": [["approve", {"what": "cake"}]]},
        "done",
    ]
    chat, agent = made(lines, tool(approve), tool(broken))
    with exported(scripted(doc(DONE), {}), tmp_path / "out") as flow:
        people = cast("dict[str, object]", flow.conversations["c"].participants)
        people["writer"] = Speaker(agent)
        graph = graph_of(flow, InMemorySaver())
        state = await graph.ainvoke({"input": {"text": "x"}}, thread())
        assert asked(state) == {"question": "cake"}
        state = await graph.ainvoke(Command(resume="yes"), thread())
    assert state["outcome"] == "success"
    failed, approved = (call[-1] for call in chat.script.calls[1:])
    assert (failed["content"], failed["is_error"]) == ("LookupError: ", True)
    assert (approved["content"], len(chat.script.calls)) == ("cake: yes", 3)


async def test_a_tool_that_asks_an_agent_leaves_the_turn_to_its_own() -> None:
    inner_chat, inner = made(["inner"])

    async def consult() -> str:
        """Ask another agent."""
        return str(messages(await inner.ainvoke({"messages": ["?"]}))[-1].text)

    _, agent = made([{"text": "", "calls": [["consult", {}]]}, "outer"], tool(consult))
    names: JsonObject = {"last": {"text": "bees"}}
    taken = await Speaker(agent).speak([{"role": "user", "content": "x"}], names)
    assert (taken.value, taken.tools) == ("outer", ("consult",))
    assert inner_chat.script.prompts == ["On {last.text}."]


def test_a_tool_is_told_of_by_its_docstring_and_signature() -> None:
    def silent(n: int) -> int:
        return n

    own = tool(count)
    assert (own.name, own.description) == ("count", "Count the words.")
    assert tool(silent, name="quiet").description == "quiet"
    assert tool(silent, description="Says nothing.").description == "Says nothing."


async def test_a_servers_tools_that_are_missing_or_fail(kb_url: str) -> None:
    _, agent = made(["x"], middleware=[Toolkit(Server("kb", url=kb_url, include=("nope",)))])
    with pytest.raises(MissingToolError, match="the MCP server kb has no tool 'nope'"):
        _ = await agent.ainvoke({"messages": ["hi"]})
    lines: list[Line] = [{"text": "", "calls": [["broken", {}], ["count", {"text": "a"}]]}, "so"]
    kit = Toolkit(Server("kb", url=kb_url, include=("broken",)))
    _, agent = made(lines, tool(count), middleware=[kit, InTurn()])
    said = messages(await agent.ainvoke({"messages": ["hi"]}))
    failed, counted = cast("list[ToolMessage]", said[2:4])
    assert (failed.status, "broken" in str(failed.text)) == ("error", True)
    assert (counted.status, str(counted.text)) == ("success", '{"words": 1}')


def test_names_that_providers_take(tmp_path: Path) -> None:
    """OpenAI takes no space in the name of a message's author, or of a schema."""
    raw = doc(DONE)
    put(raw, "participants.writer.name", "The writer")
    schema: JsonObject = {"title": "A reply", "type": "object", "properties": {}}
    put(raw, "participants.writer.response_schema", schema)
    folder = export(raw, tmp_path / "out", engine="langgraph").folder
    agents = (folder / "agents.py").read_text("utf-8")
    assert '"title": "A_reply"' in agents
    assert 'name="writer"' in agents
    assert 'Speaker(agents.writer, name="The writer")' in (folder / "flow.py").read_text("utf-8")


# ── its models ────────────────────────────────────────────────────────────────


@pytest.fixture(name="env")
def _env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    """The environment with none of the models' variables."""
    for name in VARIABLES:
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


def settings(chat: "BaseChatModel", *names: str) -> tuple[object, ...]:
    """Which model it is, and its settings of these names, its keys told."""
    found = [cast("object", getattr(chat, name)) for name in names]
    told = [
        cast("Callable[[], str]", getattr(f, "get_secret_value"))()  # noqa: B009  # untyped here
        if hasattr(f, "get_secret_value")
        else f
        for f in found
    ]
    return (type(chat).__name__, *told)


OPENAI = ("openai_api_key", "openai_api_base", "temperature", "max_tokens", "extra_body")


def test_the_environments_model(env: pytest.MonkeyPatch) -> None:
    with pytest.raises(ModelError, match="no model is named for anthropic: set LLM_MODEL"):
        _ = model()
    env.setenv("LLM_MODEL", "claude-haiku-5-5")
    env.setenv("LLM_API_KEY", "shared")
    names = ("model", "anthropic_api_key", "max_tokens", "temperature")
    said = ("ChatAnthropic", "claude-haiku-5-5", "shared")
    assert settings(model(), *names) == (*said, MAX_TOKENS, None)
    assert settings(model(temperature=0.2, max_tokens=9), *names) == (*said, 9, 0.2)
    env.setenv("LLM_PROVIDER", "other")
    with pytest.raises(ModelError, match="LLM_PROVIDER is 'other', not anthropic"):
        _ = model()


def test_a_named_providers_model_has_its_own_key(env: pytest.MonkeyPatch) -> None:
    env.setenv("OPENAI_API_KEY", "o")
    env.setenv("OPENAI_URL", "http://own/v1")
    chat = model("openai", "own", temperature=0.1, max_tokens=5)
    assert settings(chat, *OPENAI) == ("ChatOpenAI", "o", "http://own/v1", 0.1, 5, None)
    env.setenv("NVIDIA_API_KEY", "n")
    chat = model("nim", "x", max_tokens=5)
    assert settings(chat, *OPENAI) == ("ChatOpenAI", "n", NIM_URL, None, None, {"max_tokens": 5})
    local = ("ChatOpenAI", "ollama", "http://localhost:11434/v1", None, None, None)
    assert settings(model("ollama", "x"), *OPENAI) == local
    env.setenv("OLLAMA_URL", "http://box:1/")
    assert settings(model("ollama", "x"), "openai_api_base") == ("ChatOpenAI", "http://box:1/v1")
    env.setenv("GOOGLE_API_KEY", "g")
    gemini = model("gemini", "g-1", temperature=0.3, max_tokens=7)
    names = ("google_api_key", "temperature", "max_output_tokens")
    assert settings(gemini, *names) == ("ChatGoogleGenerativeAI", "g", 0.3, 7)
