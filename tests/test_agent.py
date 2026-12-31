# SPDX-License-Identifier: Apache-2.0
"""A flow as a wactorz agent, built the way wactorz builds every plugin."""

import asyncio
import json
import re
import sys
from collections.abc import Mapping
from importlib.metadata import entry_points
from pathlib import Path
from typing import ClassVar, cast

import pytest
from pydantic import JsonValue
from typing_extensions import override
from wactorz.agents.llm.base import ToolCompletion
from wactorz.agents.llm.providers.fake import FakeProvider
from wactorz.core import topics
from wactorz.core.actor import Actor
from wactorz.core.avatars import AvatarError
from wactorz.plugins import plugin_from

import waldiez
import waldiez.agent.binding as binding_module
from tests.conftest import HERE, Published, append, drop, not_installed, obj, put, read
from waldiez.agent import (
    FlowAgent,
    FlowOptionError,
    FlowRunner,
    HearsItselfError,
    InvalidInputError,
    NoModelError,
    events_topic,
    flow_input,
)
from waldiez.agent.errors import NameRefusedError
from waldiez.engine.native import Message, ToolMessage, ToolSpec
from waldiez.flow import DataPathPolicy, FlowError
from waldiez.flow.model import JsonObject
from waldiez.tools.servers import ENV_VAR

REVIEW = HERE / "flows" / "review.waldiez"

#: The fake provider's script for the review: the critic approves the second draft.
SCRIPT = {
    "Improve": "v1",  # shorter than every later key: the longest key wins
    "writer: v1": "too long",
    "critic: too long": "v2",
    "writer: v2": "Good now. APPROVED",
}


def built(
    cls: type[Actor],
    *,
    options: JsonObject | None = None,
    model: bool = True,
    mixin: type[Published] | None = None,
) -> FlowAgent:
    """The agent, built by wactorz's plugin machinery with ``Published`` (or ``mixin``) in front."""
    provider = FakeProvider(script=SCRIPT) if model else None
    front = Published if mixin is None else mixin
    actor = plugin_from(cls).build(llm_provider=provider, options=options, mixin=front)
    assert isinstance(actor, FlowAgent)
    actor.ready = True  # as one started, its tools having nothing to open
    return actor


async def call(agent: FlowAgent, payload: JsonValue) -> JsonValue:
    """The agent's answer to a task, as wactorz's own ``call`` runs it."""
    return cast("JsonValue", await agent.call(payload))


def turns(run: str | None = None) -> list[JsonObject]:
    events = [obj(payload) for _topic, payload in Published.sent]
    return [e for e in events if e["event"] == "turn" and (run is None or e["run"] == run)]


# ── export: build() ───────────────────────────────────────────────────────────


async def test_a_built_flow_runs_as_a_wactorz_agent() -> None:
    agent = built(waldiez.build(REVIEW))
    output = await call(agent, {"id": "d-7", "text": "a draft"})
    assert output == {"id": "d-7", "text": "v2"}
    topics = {topic for topic, _ in Published.sent}
    assert topics == {"extensions/waldiez/draft-review/turns"}
    events = [obj(p) for _t, p in Published.sent]
    assert len({str(e["run"]) for e in events}) == 1
    assert [e["speaker"] for e in turns()] == ["writer", "critic", "writer", "critic"]
    assert [e["event"] for e in events[-2:]] == ["end", "done"]
    assert [e["seq"] for e in events] == list(range(1, len(events) + 1))


def test_a_built_class_tells_wactorz_what_the_flow_says() -> None:
    plugin = plugin_from(waldiez.build(REVIEW))
    assert (plugin.name, plugin.kind, plugin.autostart) == ("draft-review", "actor", True)
    assert (plugin.subscribes, plugin.publishes) == (("drafts/new",), ("drafts/reviewed",))
    assert plugin.description == "Improves a draft in a writer-critic conversation."
    assert plugin.input_schema["required"] == ["text"]
    agent = built(waldiez.build(REVIEW))
    assert (agent.spec.concurrency, agent.spec.subscribes) == (2, ("drafts/new",))
    assert (
        agent.events_topic
        == events_topic("draft-review")
        == "extensions/waldiez/draft-review/turns"
    )


def test_build_takes_a_loaded_flow_and_names_its_class() -> None:
    flow = waldiez.load(REVIEW).flow
    cls = waldiez.build(flow)
    assert cls.__name__ == "DraftReviewFlow"
    assert cls.FLOW is flow


def test_descriptions_fall_back_to_the_flow_name() -> None:
    raw = read(REVIEW)
    del obj(raw["agent"])["description"]
    raw["agent"] = {**obj(raw["agent"]), "requires": {"packages": ["pydantic"], "ram_mb": 64}}
    cls = waldiez.build(raw)
    assert plugin_from(cls).description == "Draft review"
    # this waldiez first, so a node it moves to installs it
    required = {"packages": [f"waldiez=={waldiez.__version__}", "pydantic"], "ram_mb": 64}
    assert plugin_from(cls).requires == required
    assert built(cls).spec.requires == required


def test_the_flow_agent_wears_the_flows_avatar_on_both_paths() -> None:
    raw = read(REVIEW)
    put(raw, "agent.avatar", {"kind": "robot", "hat": "#ff8800", "eyes": 3})
    worn = {"kind": "robot", "hat": "#ff8800", "eyes": 3}
    assert built(waldiez.build(raw)).avatar == worn
    assert built(FlowRunner, options={"flow": raw}).avatar == worn
    assert built(waldiez.build(REVIEW)).avatar == {"kind": "function"}


def test_an_avatar_wactorz_refuses_is_left_out_with_a_warning(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def refuse(_value: object) -> dict[str, str | int]:
        raise AvatarError.too_many_parts()

    monkeypatch.setattr(binding_module, "checked_avatar", refuse)
    raw = read(REVIEW)
    put(raw, "agent.avatar", {"kind": "robot"})
    assert built(waldiez.build(raw)).avatar == {"kind": "function"}
    assert "Flow agent 'draft-review' runs without its avatar" in caplog.text


def test_a_built_agent_runs_only_its_own_flow() -> None:
    with pytest.raises(FlowOptionError, match="draft-review runs its own flow"):
        _ = built(waldiez.build(REVIEW), options={"flow": read(REVIEW)})


def test_what_the_flows_engine_cannot_run_is_refused_up_front(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    raw = read(REVIEW)
    put(raw, "engine", "langgraph")
    agent = waldiez.build(raw)
    monkeypatch.setattr("importlib.util.find_spec", not_installed)
    with pytest.raises(FlowError, match="what the LangGraph engine does not run yet") as caught:
        _ = agent(llm_provider=FakeProvider())
    assert "/engine: the LangGraph engine needs its extra" in str(caught.value)


# ── runs ──────────────────────────────────────────────────────────────────────


async def test_concurrent_runs_keep_their_own_state() -> None:
    agent = built(waldiez.build(REVIEW))
    outputs = await asyncio.gather(
        call(agent, {"id": "a", "text": "first"}), call(agent, {"id": "b", "text": "second"})
    )
    assert outputs == [{"id": "a", "text": "v2"}, {"id": "b", "text": "v2"}]
    runs = {str(e["run"]) for e in turns()}
    assert len(runs) == len(outputs)
    for run in runs:
        assert [e["turn"] for e in turns(run)] == [1, 2, 3, 4]


async def test_input_that_breaks_the_schema_fails_and_nothing_runs() -> None:
    agent = built(waldiez.build(REVIEW))
    with pytest.raises(InvalidInputError, match="breaks the flow's input_schema") as caught:
        _ = await call(agent, {"id": 7})
    assert caught.value.errors == ["'text' is a required property", "7 is not of type 'string'"]
    assert Published.sent == []


async def test_text_arrives_as_the_text_field() -> None:
    assert flow_input("hello") == {"text": "hello"}
    assert flow_input([1, 2]) == {"text": "[1, 2]"}
    assert flow_input({"a": 1}) == {"a": 1}
    raw = read(REVIEW)
    del obj(raw["agent"])["input_schema"]
    put(raw, "agent.output", {"text": "{result}"})
    agent = built(waldiez.build(raw))
    assert await call(agent, "a draft") == {"text": "v2"}


async def test_without_the_system_model_a_run_says_why() -> None:
    agent = built(waldiez.build(REVIEW), model=False)
    with pytest.raises(NoModelError, match="draft-review: wactorz gave this agent no model"):
        _ = await call(agent, {"text": "a draft"})


class ProviderDownError(RuntimeError):
    """What a provider that is down raises."""

    def __init__(self) -> None:
        """Say the provider is down."""
        super().__init__("provider down")


class Down:
    """A model provider that is down: every completion raises."""

    async def complete(
        self, messages: list[Message], system: str = "", **kwargs: float
    ) -> tuple[str, Mapping[str, object]]:
        _ = messages, system, kwargs
        raise ProviderDownError

    async def complete_with_tools(
        self, messages: list[ToolMessage], tools: list[ToolSpec], system: str = "", **kwargs: float
    ) -> ToolCompletion:
        _ = messages, tools, system, kwargs
        raise ProviderDownError


def down(mixin: type[Published]) -> FlowAgent:
    """The review agent, on a provider that is down."""
    actor = built(waldiez.build(REVIEW), mixin=mixin)
    actor.completer = Down()
    return actor


class Unheard(Published):
    """Records nothing, and the done that says a run broke cannot be sent either."""

    @override
    async def publish(self, topic: str, payload: JsonValue, **_kwargs: object) -> None:
        if obj(payload)["event"] == "done":
            raise ConnectionError(topic)
        await super().publish(topic, payload)


async def test_a_run_that_breaks_is_told_done_with_the_error() -> None:
    actor = down(Published)
    with pytest.raises(RuntimeError, match="provider down"):
        _ = await call(actor, {"text": "a draft"})
    [(_topic, last)] = Published.sent[-1:]
    assert obj(last)["seq"] == len(Published.sent)  # after the writer's speaking, numbered on
    assert {k: v for k, v in obj(last).items() if k not in {"run", "seq"}} == {
        "event": "done",
        "outcome": "error",
        "conversation": None,
        "reason": "ProviderDownError: provider down",
        "output": None,
        "total_cost_usd": None,
    }
    assert actor.runs() == {}


async def test_a_run_that_breaks_raises_its_own_error_when_telling_it_fails_too(
    caplog: pytest.LogCaptureFixture,
) -> None:
    actor = down(Unheard)
    with pytest.raises(RuntimeError, match="provider down"):
        _ = await call(actor, {"text": "a draft"})
    assert "could not say run" in caplog.text


def test_the_feed_says_which_flow_is_running() -> None:
    agent = built(waldiez.build(REVIEW))
    described = agent._current_task_description()  # noqa: SLF001  # pyright: ignore[reportPrivateUsage] - wactorz's hook
    assert described == "running flow 'Draft review'"


# ── data: the flow runner ─────────────────────────────────────────────────────


async def test_the_flow_runner_runs_the_flow_a_spawn_hands_it() -> None:
    runner = plugin_from(FlowRunner).build(
        name="desk-1",
        llm_provider=FakeProvider(script=SCRIPT),
        options={"flow": read(REVIEW)},
        mixin=Published,
    )
    assert isinstance(runner, FlowAgent)
    assert (runner.name, runner.spec.publishes) == ("desk-1", "drafts/reviewed")
    assert await call(runner, {"id": "d", "text": "a draft"}) == {"id": "d", "text": "v2"}
    assert {topic for topic, _ in Published.sent} == {"extensions/waldiez/desk-1/turns"}


def test_the_actors_name_is_wactorzs_to_give() -> None:
    # Unnamed, a plugin is built under its own name; main names a spawn itself.
    assert built(FlowRunner, options={"flow": read(REVIEW)}).name == "waldiez-flow-runner"


def test_a_flow_option_is_never_read_as_a_path(tmp_path: Path) -> None:
    secret = tmp_path / "secret.json"
    _ = secret.write_text('{"version": "TOP-SECRET"}')
    givens: list[JsonValue] = [str(secret), secret.read_text(), ["not", "a", "flow"]]
    for given in givens:
        with pytest.raises(FlowOptionError, match="never a path or text") as caught:
            _ = built(FlowRunner, options={"flow": given})
        assert "TOP-SECRET" not in str(caught.value)


@pytest.mark.parametrize(
    ("where", "topic", "message"),
    [
        ("subscribes", "agents/#", "reaches wactorz's own topics"),
        ("subscribes", "#", "reaches wactorz's own topics"),
        ("subscribes", ["drafts/new", "$SYS/broker"], "reaches wactorz's own topics"),
        ("publishes", "main/chat", "is one of wactorz's own topics"),
        ("subscribes", "extensions/waldiez/+/turns", "reaches wactorz's own topics"),
        (
            "subscribes",
            ["drafts/new", "extensions/waldiez/other/turns"],
            "reaches wactorz's own topics",
        ),
        ("publishes", "extensions/waldiez/other/turns", "is one of wactorz's own topics"),
        ("publishes", "lab2/agents/a1/commands", "is one of wactorz's own topics"),
        ("subscribes", ["drafts/new", "lab2/nodes/+/log"], "reaches wactorz's own topics"),
    ],
)
def test_the_data_path_keeps_flows_off_wactorzs_own_topics(
    where: str, topic: JsonValue, message: str
) -> None:
    raw = read(REVIEW)
    put(raw, f"agent.{where}", topic)
    if topic == "#":
        drop(raw, "agent.publishes")  # which it would take in
    with pytest.raises(FlowError, match=re.escape(message)):
        _ = built(FlowRunner, options={"flow": raw})
    _ = waldiez.build(raw)  # an export is a person's choice


@pytest.mark.parametrize("name", ["_edit", "a/b", "na\x01me", "a#"])
def test_an_agent_is_given_no_name_its_runs_could_not_be_followed_by(name: str) -> None:
    with pytest.raises(NameRefusedError, match=re.escape(repr(name))):
        _ = FlowRunner(read(REVIEW), name=name)


@pytest.mark.parametrize(
    "topic",
    ["extensions/waldiez/+/turns", "extensions/waldiez/draft-review/#", "extensions/waldiez/#"],
)
def test_an_agent_never_subscribes_to_its_own_events(topic: str) -> None:
    raw = read(REVIEW)
    put(raw, "agent.subscribes", ["drafts/new", topic])
    with pytest.raises(HearsItselfError, match="would take in its own events"):
        _ = built(waldiez.build(raw))
    put(
        raw, "agent.subscribes", "extensions/waldiez/other-agent/turns"
    )  # another agent's: a person's choice
    _ = built(waldiez.build(raw))


@pytest.fixture
def namespace(monkeypatch: pytest.MonkeyPatch) -> str:
    """An install with a namespace, as ``WACTORZ_NAMESPACE=lab`` makes it."""
    monkeypatch.setattr(topics, "NAMESPACE", "lab")
    return "lab"


def test_the_events_topic_is_bare_whatever_the_namespace(namespace: str) -> None:
    # As the dashboard shows it, which is what a run is followed by; wactorz adds the namespace.
    assert events_topic("desk") == "extensions/waldiez/desk/turns"
    assert topics.wire_topic(events_topic("desk")).startswith(f"{namespace}/extensions/")


@pytest.mark.usefixtures("namespace")
@pytest.mark.parametrize(
    ("where", "topic"),
    [
        ("subscribes", "lab/extensions/waldiez/+/turns"),
        ("subscribes", "lab/#"),
        ("publishes", "lab/extensions/waldiez/desk/turns"),
    ],
)
def test_the_data_path_sees_wactorzs_topics_under_the_namespace(where: str, topic: str) -> None:
    raw = read(REVIEW)
    put(raw, f"agent.{where}", topic)
    with pytest.raises(FlowError, match="wactorz's own topics"):
        _ = built(FlowRunner, options={"flow": raw})


@pytest.mark.usefixtures("namespace")
@pytest.mark.parametrize("where", ["subscribes", "publishes"])
def test_a_topic_of_the_worlds_may_start_as_the_namespace_does(where: str) -> None:
    raw = read(REVIEW)
    put(raw, f"agent.{where}", "lab/temperature")
    assert built(FlowRunner, options={"flow": raw}).flow.agent.name == "draft-review"


@pytest.mark.usefixtures("namespace")
@pytest.mark.parametrize("topic", ["extensions/waldiez/#", "lab/extensions/waldiez/+/turns"])
def test_an_agent_knows_its_own_events_under_the_namespace(topic: str) -> None:
    raw = read(REVIEW)
    put(raw, "agent.subscribes", topic)
    with pytest.raises(HearsItselfError, match="would take in its own events"):
        _ = built(waldiez.build(raw))


def test_the_flow_runner_is_registered_and_waits_to_be_spawned() -> None:
    target = "waldiez.agent:FlowRunner"
    found = [e for e in entry_points(group="wactorz.agents") if e.value == target]
    assert [e.name for e in found] == ["waldiez-flow-runner"]
    plugin = plugin_from(FlowRunner)
    assert (plugin.name, plugin.autostart) == ("waldiez-flow-runner", False)


def test_the_flow_runner_needs_a_flow_and_applies_the_data_path() -> None:
    with pytest.raises(FlowOptionError, match="needs the flow to run"):
        _ = built(FlowRunner)
    with pytest.raises(FlowError, match="a module tool is code"):
        _ = built(FlowRunner, options={"flow": read(HERE / "flows" / "support.waldiez")})


def test_the_deployment_sets_the_runners_policy_not_the_spawn() -> None:
    class Allowing(FlowRunner):
        POLICY: ClassVar[DataPathPolicy | None] = DataPathPolicy(
            actor_allowlist=frozenset({"uptime"})
        )

    raw = read(REVIEW)
    put(raw, "participants.helper", {"kind": "agent", "name": "helper", "actor": "uptime"})
    append(raw, "conversations.review.participants", "helper")
    with pytest.raises(FlowError, match="not in this flow runner's allowlist"):
        _ = built(FlowRunner, options={"flow": raw})
    _ = built(Allowing, options={"flow": raw})


def test_topics_may_be_none_one_or_many() -> None:
    raw = read(REVIEW)
    del obj(raw["agent"])["subscribes"]
    del obj(raw["agent"])["publishes"]
    plugin = plugin_from(waldiez.build(raw))
    assert (plugin.subscribes, plugin.publishes) == ((), ())
    put(raw, "agent.subscribes", ["drafts/new", "drafts/urgent"])
    assert plugin_from(waldiez.build(raw)).subscribes == ("drafts/new", "drafts/urgent")


async def test_a_flow_agent_takes_a_flow_in_code_for_export() -> None:
    raw = read(REVIEW)
    del obj(raw["agent"])["publishes"]
    agent = FlowAgent(flow=raw, llm_provider=FakeProvider(script=SCRIPT))
    assert agent.spec.publishes is None
    runner = built(FlowRunner, options={"flow": raw})  # no publishes: nothing to refuse
    assert runner.spec.publishes is None


# ── tools ─────────────────────────────────────────────────────────────────────


def export_folder(folder: Path) -> Path:
    """An exported folder: the review flow, its writer offered a tool from ``tools.py``."""
    raw = read(REVIEW)
    put(raw, "tools", {"count": {"kind": "module", "ref": "tools:count"}})
    put(raw, "participants.writer.tools", ["count"])
    _ = (folder / "flow.waldiez").write_text(json.dumps(raw), "utf-8")
    _ = (folder / "tools.py").write_text(
        "def count(text: str) -> int:\n    return len(text.split())\n", "utf-8"
    )
    return folder / "flow.waldiez"


async def test_an_export_imports_its_tools_from_its_own_folder(tmp_path: Path) -> None:
    path = export_folder(tmp_path)
    for source in (path, str(path)):
        cls = waldiez.build(source)
        assert tmp_path == cls.FOLDER
        agent = built(cls)
        assert await agent.tools["count"].call("count", {"text": "a b"}) == len(["a", "b"])


def test_a_flow_given_as_data_has_no_folder_unless_told(tmp_path: Path) -> None:
    raw = read(export_folder(tmp_path))
    assert waldiez.build(raw).FOLDER is None
    assert waldiez.build(json.dumps(raw)).FOLDER is None
    assert tmp_path == waldiez.build(raw, folder=tmp_path).FOLDER
    with pytest.raises(FlowError, match="needs the flow's folder to import from"):
        _ = built(waldiez.build(raw))


async def test_an_agent_connects_its_mcp_servers_while_it_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    script = HERE / "mcp_kb.py"
    servers = tmp_path / "servers.json"
    _ = servers.write_text(json.dumps({"kb": {"command": [sys.executable, str(script)]}}), "utf-8")
    monkeypatch.setenv(ENV_VAR, str(servers))
    monkeypatch.chdir(tmp_path)  # a started agent keeps wactorz's state in ./state
    raw = read(REVIEW)
    put(raw, "tools", {"kb": {"kind": "mcp", "server": "kb", "include": ["shout"]}})
    put(raw, "participants.writer.tools", ["kb"])
    agent = built(waldiez.build(raw))
    kb = agent.tools["kb"]
    assert kb.specs == []
    await agent.on_start()
    try:
        assert [spec["name"] for spec in kb.specs] == ["shout"]
        assert await kb.call("shout", {"text": "hi"}) == "HI"
    finally:
        await agent.on_stop()
    assert kb.specs == []
