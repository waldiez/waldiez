# SPDX-License-Identifier: Apache-2.0
"""Code on wactorz: its agents with no flow, and the flow as an agent of wactorz."""

import ast
import asyncio
import builtins
import importlib
from collections.abc import AsyncIterator, Generator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar, cast

import pytest
from wactorz import FunctionAgent
from wactorz.agents.llm.providers.fake import FakeProvider
from wactorz.plugins import plugin_from

from tests.ag2_scripted import Line, Scripted, scripted
from tests.conftest import Published, obj, put
from tests.flow_code import Code, imported
from tests.test_ag2 import PERSON, doc, turns
from tests.test_ag2_actors import with_desk
from tests.test_ag2_runs import picking
from tests.test_mcp import kb_url
from waldiez.export import export
from waldiez.export._workflow.parts import TurnFailedError
from waldiez.export._workflow.routing import Exit, Turn
from waldiez.export._workflow.wactorz import deployed, models
from waldiez.export._workflow.wactorz.agent import Agent
from waldiez.export._workflow.wactorz.models import HOST, Model, ModelError, cost
from waldiez.export._workflow.wactorz.runner import NotOnWactorzError
from waldiez.export._workflow.wactorz.tools import MissingToolError, Tool, offered, tool
from waldiez.flow.model import JsonObject

if TYPE_CHECKING:
    from types import ModuleType

    from pydantic import JsonValue

    from waldiez.export._workflow.servers import Server

__all__ = ["kb_url"]  # its fixture

CODE = Code("wactorz")
DONE: JsonObject = {"transitions": [], "default": {"kind": "terminate", "reason": "said"}}


# ── its agents ────────────────────────────────────────────────────────────────


def count(text: str, times: int = 1) -> dict[str, int]:
    """Count the words.

    Not its letters.
    """
    return {"words": len(text.split()) * times}


def silent() -> None:
    pass


@pytest.fixture(name="model")
def _model(monkeypatch: pytest.MonkeyPatch) -> Scripted:
    """The model of every agent, with lines of its own."""
    kept = Scripted([])

    def made(_provider: str, _name: str) -> Scripted:
        return kept

    monkeypatch.setattr(models, "_made", made)
    return kept


async def test_an_agent_answers_with_no_flow(model: Scripted) -> None:
    model.lines = ["hello"]
    agent = Agent("Writer", "Write {last.text}.", Model("openai", "m", temperature=0.5))
    reply = await agent.ask("hi")
    assert (reply.text, reply.value, reply.tools, reply.exit) == ("hello", "hello", (), None)
    assert reply.cost_usd > 0
    _ = await agent.ask([{"role": "user", "content": "more"}], prompt="Write.")
    assert model.prompts == ["Write {last.text}.", "Write."]
    assert [call[-1]["content"] for call in model.calls] == ["hi", "more"]


async def test_an_agent_calls_its_tools(model: Scripted) -> None:
    calls: list[JsonValue] = [
        ["count", {"text": "two bees", "times": 2}],
        ["count", {"times": "many"}],
        ["nothing", {}],
    ]
    model.lines = [{"text": "", "calls": calls}, "four"]
    agent = Agent("Writer", "Count.", Model(), [tool(count)])
    reply = await agent.ask("how many?")
    assert (reply.text, reply.tools) == ("four", ("count",))
    right, wrong, missing = model.calls[1][-3:]
    assert right["content"] == '{"words": 4}'
    assert (wrong["is_error"], missing["is_error"]) == (True, True)
    assert str(wrong["content"]).startswith("the arguments do not fit: text: ")
    assert missing["content"] == "there is no tool 'nothing' here"


@pytest.mark.parametrize("name", ["count", "nothing"], ids=["its-tool", "no-tool"])
async def test_an_agent_that_only_calls_tools_fails_its_turn(model: Scripted, name: str) -> None:
    calls: list[JsonValue] = [[name, {"text": "x"}]]
    model.lines = [{"text": "still counting", "calls": calls}]
    with pytest.raises(TurnFailedError, match=r"^Writer was still calling tools at its 10th reply"):
        _ = await Agent("Writer", "Count.", Model(), [tool(count)]).ask("go")


async def test_a_provider_may_have_nothing_to_send_back_before_the_results(
    model: Scripted,
) -> None:
    model.lines = [{"text": "", "bare": True, "calls": [["count", {"text": "x"}]]}, "one"]
    reply = await Agent("Writer", "Count.", Model(), [tool(count)]).ask("go")
    assert (reply.text, [m["role"] for m in model.calls[1]]) == ("one", ["user", "tool"])


async def test_an_exit_ends_the_turn_and_what_is_called_after_it_is_not(model: Scripted) -> None:
    schema: JsonObject = {"type": "object", "properties": {}}
    model.lines = [{"text": "bye", "finish": True, "calls": [["count", {"text": "x"}]]}]
    agent = Agent("Writer", "Count.", Model(), [tool(count)])
    reply = await agent.ask("go", exits=[Exit("finish", "End it.", schema)])
    assert (reply.text, reply.tools, reply.exit) == ("bye", (), ("finish", {}))


async def test_a_tool_is_told_of_by_its_docstring_and_signature() -> None:
    assert tool(count) == Tool(count, "count", "Count the words.")
    assert tool(str.upper, name="up", description="Shout.").description == "Shout."
    assert tool(silent).description == "silent"
    async with offered([tool(count, name="c", description="Counts.")]) as found:
        spec = found["c"].spec
    assert (spec["name"], spec["description"]) == ("c", "Counts.")
    parameters = cast("JsonObject", spec["parameters"])
    assert parameters["properties"] == {
        "text": {"type": "string"},
        "times": {"default": 1, "type": "integer"},
    }
    assert parameters["required"] == ["text"]


async def test_a_server_without_a_tool_the_flow_takes_is_refused(
    kb_url: str,  # the fixture
) -> None:
    from waldiez.export._workflow.servers import Server as Kept  # noqa: PLC0415  # as a folder does

    server: Server = Kept("kb", url=kb_url, include=("nothing",))
    with pytest.raises(MissingToolError, match="the MCP server kb has no tool 'nothing'"):
        async with offered([server]):
            pass


# ── its models ────────────────────────────────────────────────────────────────


async def test_a_model_is_wactorzs_provider_made_once(monkeypatch: pytest.MonkeyPatch) -> None:
    made: list[tuple[str, str]] = []

    def provider(name: str, model: str) -> FakeProvider:
        made.append((name, model))
        return FakeProvider(model)

    monkeypatch.setattr(models, "agent_provider", provider)
    monkeypatch.setattr(models, "CONFIG", _Config())
    agent = Agent("Writer", "Count.", Model(), [tool(count)])  # the fake calls no tool
    assert "fake LLM provider" in (await agent.ask("a")).text
    _ = await agent.ask("b")
    # Tried on the fake, a model the flow names is the fake too: nothing is called.
    _ = await Agent("Other", "Count.", Model("openai", "gpt-5")).ask("c")
    assert made == [("fake", "some-model")]
    monkeypatch.setattr(models, "CONFIG", _Config("ollama"))
    _ = await Agent("Other", "Count.", Model("openai", "gpt-5")).ask("d")
    assert made == [("fake", "some-model"), ("openai", "gpt-5")]


class _Config:
    """wactorz's settings, those read here."""

    def __init__(self, provider: str = "fake") -> None:
        self.llm_provider: str = provider
        self.llm_model: str = "some-model"


def test_a_reply_with_no_cost_costs_nothing() -> None:
    assert (cost({}), cost({"cost_usd": None}), cost({"cost_usd": 2})) == (0.0, 0.0, 2.0)


# ── its routing ───────────────────────────────────────────────────────────────


def test_a_turn_is_read_as_the_flow_reads_it() -> None:
    context: JsonObject = {"desk": {"name": "sales"}}
    names: JsonObject = {"last": {"text": "Bye!"}}
    turn = Turn("a", "Bye!", ("look",), context, ("b", "a"), names)
    assert (turn.following, turn.called("look"), turn.called("t")) == ("b", True, False)
    assert turn.says("bye", exactly=True)
    assert not turn.says("bye", case_sensitive=True)
    assert turn.left("desk.name", "sales")
    assert not turn.left("desk.other", None)
    turn.set({"said": "{last.text}"})
    assert context["said"] == "Bye!"


def routing_of(folder: Path, transitions: "JsonValue", default: "JsonValue" = None) -> str:
    """The route function of a flow with these transitions."""
    raw = doc({"transitions": transitions} | ({} if default is None else {"default": default}))
    put(raw, "conversations.c.context", {"ready": False})
    put(raw, "participants.writer.tools", ["t"])
    put(raw, "tools", {"t": {"kind": "mcp", "url": "http://kb"}})
    text = (export(raw, folder, engine="wactorz", force=True).folder / "flow.py").read_text("utf-8")
    return text.partition("each turn in c.")[2].partition("\n\n\n")[0].partition("\n")[2]


def test_a_route_is_written_as_plain_ifs(tmp_path: Path) -> None:
    by: JsonObject = {"kind": "from", "participant": "writer"}
    always: JsonObject = {"kind": "always"}
    bye: JsonObject = {"kind": "text_equals", "text": "bye", "case_sensitive": True}
    ready: JsonObject = {"kind": "context_equals", "key": "ready", "value": True}
    never: JsonObject = {"kind": "not", "condition": always}
    either: JsonObject = {"kind": "any", "of": [bye, {"kind": "any", "of": [ready, never]}]}
    both: JsonObject = {"kind": "all", "of": [by, always, either]}
    end: JsonObject = {"kind": "terminate", "reason": "no", "outcome": "failure"}
    written = routing_of(
        tmp_path / "ifs",
        [
            {"id": "late", "when": {"kind": "not", "condition": by}, "then": {"kind": "stay"}},
            {"id": "never", "when": never, "then": {"kind": "stay"}},
            {
                "id": "first",
                "priority": 5,
                "when": both,
                "set": {"said": "{last.text}"},
                "then": end,
            },
            {
                "id": "twice",
                "when": {"kind": "not", "condition": {"kind": "not", "condition": ready}},
                "then": {"kind": "round_robin"},
            },
            {"id": "tool", "when": {"kind": "tool_called", "tool": "t"}, "then": end},
        ],
    )
    assert written == (
        "    if (\n"
        '        turn.by == "writer"\n'
        '        and (turn.says("bye", exactly=True, case_sensitive=True)'
        ' or turn.left("ready", True))\n'
        "    ):\n"
        '        turn.set({"said": "{last.text}"})\n'
        '        return End("no", "failure")\n'
        '    if turn.by != "writer":\n'
        "        return turn.by\n"
        '    if turn.left("ready", True):\n'
        "        return turn.following\n"
        '    if turn.called("t"):\n'
        '        return End("no", "failure")\n'
        '    return End("no_route")'
    )


def test_nothing_is_written_after_what_always_holds(tmp_path: Path) -> None:
    always: JsonObject = {"kind": "any", "of": [{"kind": "always"}]}
    none: JsonObject = {"kind": "all", "of": [{"kind": "always"}]}
    then: JsonObject = {"kind": "initiator"}
    transitions: list[JsonValue] = [
        {"id": "a", "when": always, "set": {"n": 1}, "then": then},
        {"id": "b", "when": none, "then": {"kind": "stay"}},
    ]
    assert routing_of(tmp_path / "a", transitions, {"kind": "stay"}) == (
        '    turn.set({"n": 1})\n    return "writer"'
    )
    assert routing_of(tmp_path / "b", transitions[1:]) == "    return turn.by"


# ── another agent of wactorz ──────────────────────────────────────────────────

LINES: dict[str, list[Line]] = {"writer": ["v1", "v2"]}


@pytest.mark.parametrize(
    "answers",
    [
        [{"ok": False}, "fine"],
        [TimeoutError()],
        [LookupError("no agent named 'desk'")],
        [RuntimeError("it failed")],
    ],
    ids=["answers", "silent", "missing", "failing"],
)
async def test_another_agent_is_asked_as_the_engine_asks_it(
    answers: list[object], tmp_path: Path
) -> None:
    actors = {"desk": answers}
    raw = with_desk()
    _ = await CODE.same_as_native(raw, tmp_path / "out", LINES, actors=actors)
    assert not (tmp_path / "out" / "run.py").exists()
    assert "It asks wactorz agents (`desk`)" in (tmp_path / "out" / "README.md").read_text("utf-8")
    raw = picking({"participant": "desk"})
    _ = obj(raw["participants"]).pop("fn")
    _ = raw.pop("tools")
    lines: dict[str, list[Line]] = {"writer": ["v1"], "critic": ["ok"]}
    _ = await CODE.same_as_native(raw, tmp_path / "pick", lines, actors=actors)


async def test_an_answer_that_is_not_json_is_its_text(tmp_path: Path) -> None:
    run = scripted(with_desk(), LINES, None, {"desk": [object()]})
    events = await CODE.run(run, tmp_path / "out", {"text": "x"})
    assert str(turns(events)[1][1]).startswith("<object object")


async def test_another_agent_is_asked_only_on_wactorz(tmp_path: Path) -> None:
    run = scripted(with_desk(), LINES)
    folder = export(run.flow.to_json(), tmp_path / "out").folder
    with (
        imported(folder, run.llms, "wactorz") as flow,
        pytest.raises(NotOnWactorzError, match=r"it asks the wactorz agent 'desk'.*agent\.py"),
    ):
        _ = await flow.run({"text": "x"})


async def test_one_who_speaks_twice_is_told_it_is_its_turn(tmp_path: Path) -> None:
    raw = doc({"transitions": [], "default": {"kind": "stay"}}, max_turns=2)
    run, _ = await CODE.same_as_native(raw, tmp_path / "out", {"writer": ["v1", "v2"]})
    assert run.llms["writer"].calls[1][-1]["content"] == "(Your turn.)"


# ── the flow as an agent ──────────────────────────────────────────────────────


@contextmanager
def deployed_as(raw: JsonObject, folder: Path) -> "Generator[ModuleType]":
    """The ``agent.py`` of ``raw``, exported to ``folder``."""
    with imported(export(raw, folder).folder, {}, "wactorz"):
        yield importlib.import_module("agent")


class Quiet(Published):
    """An agent that keeps what it logs, and whose person answers "fine"."""

    last_asked: ClassVar[object] = None

    async def log(self, message: str, level: str = "info") -> None:
        """Keep it."""
        Published.sent.append((level, message))

    async def ask_operator(self, text: str, **asked: "JsonValue") -> str:
        """The person's answer; none in time, when there is a time."""
        Quiet.last_asked = asked.pop("id")
        Published.sent.append((text, asked))
        if asked["timeout"] is not None:
            raise TimeoutError
        return "fine"

    async def close_question(self, question_id: str, reason: str) -> bool:
        """Keep that it was closed."""
        assert question_id == Quiet.last_asked
        Published.sent.append(("closed", reason))
        return True


def built(target: object, llm: object) -> FunctionAgent:
    """The actor wactorz makes of ``target``."""
    actor = plugin_from(target).build(llm_provider=llm, mixin=Quiet)
    assert isinstance(actor, FunctionAgent)
    return actor


async def test_the_flow_is_an_agent_whose_models_and_people_are_reached_through_it(
    tmp_path: Path,
) -> None:
    raw = doc({"transitions": [], "default": {"kind": "round_robin"}}, max_turns=2)
    put(raw, "participants.critic", {**PERSON, "prompt": "Well?"})
    raw["agent"] = {
        "name": "class",
        "entry": "c",
        "subscribes": ["drafts/#"],
        "publishes": "reviews",
        "description": "Reviews drafts.",
        "requires": {"packages": ["rich"], "ram_mb": 64},
        "concurrency": 2,
        "output": {"said": "{result}"},
        "avatar": {"kind": "monitor"},
    }
    llm = Scripted(["v1"])
    with deployed_as(raw, tmp_path / "out") as module:
        agent = built(cast("object", module.class_), llm)
        spec = agent.spec
        assert (spec.name, spec.subscribes, spec.publishes) == ("class", ("drafts/#",), "reviews")
        assert (spec.description, spec.concurrency) == ("Reviews drafts.", 2)
        assert spec.requires == {
            "ram_mb": 64,
            "packages": ["jsonschema>=4.23", "pydantic>=2.11", "rich"],
        }
        assert cast("object", await agent.call("a draft")) == {"said": "fine"}
        assert cast("object", await agent.call({"text": "a draft"})) == {"said": "fine"}
        assert cast("object", await agent.call(["a", 1])) == {"said": "fine"}
    assert llm.prompts == [
        "Write on a draft.",
        "Write on a draft.",
        'Write on ["a", 1].',
    ]
    asked = {"options": (), "timeout": None, "context": "Writer: v1", "free_text": True}
    assert Published.sent[:3] == [
        ("info", "c, turn 1: writer"),
        ("Well?", asked),
        ("info", "c, turn 2: critic"),
    ]
    assert agent.metrics.llm_cost_usd > 0  # what its models cost is its own
    assert HOST.get() is None


async def test_a_question_nobody_answered_in_time_is_closed(tmp_path: Path) -> None:
    raw = doc({"transitions": [], "default": {"kind": "round_robin"}}, max_turns=2)
    put(raw, "participants.critic", {**PERSON, "timeout_s": 5})
    with deployed_as(raw, tmp_path / "out") as module:
        agent = built(cast("object", module.ag2_test), Scripted(["v1"]))
        gives = cast("JsonObject", await agent.call("a draft"))
    assert obj(gives["error"])["reason"] == "Pat did not answer within 5s"
    assert ("closed", "the run that asked this no longer waits for it") in Published.sent


async def test_an_agent_asks_the_flows_other_models_and_needs_one_of_wactorzs_own(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    raw = doc(DONE)
    put(raw, "models", {"own": {"provider": "openai", "model": "gpt-5"}})
    put(raw, "participants.writer.model", "own")
    other = Scripted(["from gpt-5"])

    def llm_for(_self: object, _provider: str, _name: str) -> Scripted:
        return other

    monkeypatch.setattr(FunctionAgent, "llm_for", llm_for)
    with deployed_as(raw, tmp_path / "own") as module:
        agent = built(cast("object", module.ag2_test), None)
        assert cast("object", await agent.call("x")) == {"result": "from gpt-5"}
    with deployed_as(doc(DONE), tmp_path / "system") as module:
        agent = built(cast("object", module.ag2_test), None)
        with pytest.raises(ModelError, match="start it with --llm"):
            _ = cast("object", await agent.call("x"))


SCHEDULED: JsonObject = {
    "name": "morning-paper",
    "entry": "c",
    "publishes": "papers",
    "schedule": {"type": "interval", "seconds": 60},
    "schedule_input": {"text": "bees"},
}


@pytest.fixture(name="ticks")
def _ticks(monkeypatch: pytest.MonkeyPatch) -> list[datetime | None]:
    """Two ticks for every schedule; what each was told was the last."""
    told: list[datetime | None] = []

    async def nothing(_self: object) -> None:
        """Start nothing: there is no broker."""

    async def ticks(_schedule: object, last: datetime | None) -> AsyncIterator[datetime]:
        told.append(last)
        for hour in (6, 7):
            yield datetime(2026, 1, 1, hour, tzinfo=UTC)

    monkeypatch.setattr(FunctionAgent, "on_start", nothing)
    monkeypatch.setattr(deployed, "ticks", ticks)
    return told


async def test_an_agent_with_a_schedule_runs_at_each_tick(
    ticks: list[datetime | None], tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    raw = doc(DONE)
    raw["agent"] = dict(SCHEDULED)
    llm = Scripted(["news"])
    with deployed_as(raw, tmp_path / "out") as module:
        target = cast("object", module.MorningPaperAgent)
        agent = built(target, llm)
        assert agent.name == "morning-paper"
        await agent.on_start()
        await asyncio.sleep(0.1)
        papers = [sent for sent in Published.sent if sent[0] == "papers"]
        assert papers == [("papers", {"result": "news"})] * 2
        llm.problem = RuntimeError("no model today")
        again = built(target, llm)
        again.persist(deployed.LAST_TICK, cast("object", agent.recall(deployed.LAST_TICK)))
        await again.on_start()
        await asyncio.sleep(0.1)
    assert ticks == [None, datetime(2026, 1, 1, 7, tzinfo=UTC)]
    assert "a scheduled run failed" in caplog.text
    assert [sent for sent in Published.sent if sent[0] == "papers"] == papers


async def test_a_schedule_whose_moment_has_passed_is_said_and_what_is_made_kept_to_itself(
    ticks: list[datetime | None], tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    raw = doc(DONE)
    once: JsonObject = {"type": "once", "at": "2020-01-01T00:00:00"}
    raw["agent"] = {**SCHEDULED, "schedule": once}
    _ = raw["agent"].pop("publishes")
    with deployed_as(raw, tmp_path / "once") as module:
        agent = built(cast("object", module.MorningPaperAgent), Scripted(["news"]))
        await agent.on_start()
        await asyncio.sleep(0.1)
    assert ticks == []
    assert "its schedule's one moment has passed" in caplog.text
    raw["agent"]["schedule"] = {"type": "cron", "expr": "0 6 * * *"}
    _ = raw["agent"].pop("schedule_input")
    with deployed_as(raw, tmp_path / "cron") as module:
        agent = built(cast("object", module.MorningPaperAgent), Scripted(["news"]))
        await agent.on_start()
        await asyncio.sleep(0.1)
    assert [sent for sent in Published.sent if sent[0] == "papers"] == []
    requirements = (tmp_path / "cron" / "requirements.txt").read_text("utf-8")
    assert "wactorz[anthropic,cron]>=" in requirements


@pytest.mark.parametrize("name", ["2nd-opinion", "dict", "class", "me", "review"])
@pytest.mark.parametrize("timed", [False, True])
def test_the_agent_s_file_is_python_whatever_the_agent_and_the_flow_are_called(
    name: str,
    timed: bool,  # noqa: FBT001  # a case's
    tmp_path: Path,
) -> None:
    raw = doc(DONE)
    put(raw, "name", 'a "flow"\u0000 of\u0007 mine\\')
    put(raw, "agent.name", name)
    if timed:
        put(raw, "agent.schedule", {"type": "interval", "seconds": 60})
    done = export(raw, tmp_path / "out", engine="wactorz")
    read_ = {path.name: ast.parse(path.read_text("utf-8")) for path in done.folder.glob("*.py")}
    made = {
        node.name
        for node in read_["agent.py"].body
        if isinstance(node, ast.AsyncFunctionDef | ast.ClassDef)
    }
    assert made.isdisjoint([*dir(builtins), "payload", "me"])
    assert done.run_command.split("agent:")[1].split()[0] in made
