# SPDX-License-Identifier: Apache-2.0
"""A flow as a wactorz agent, built the way wactorz builds every plugin."""

import asyncio
from importlib.metadata import entry_points
from typing import ClassVar, cast

import pytest
from pydantic import JsonValue
from wactorz.agents.llm.providers.fake import FakeProvider
from wactorz.core.actor import Actor
from wactorz.plugins import plugin_from

import waldiez
from tests.conftest import HERE, append, obj, put, read
from waldiez.agent import (
    FlowAgent,
    FlowOptionError,
    FlowRunner,
    NoModelError,
    events_topic,
    flow_input,
)
from waldiez.flow import DataPathPolicy, FlowError
from waldiez.flow.model import JsonObject

REVIEW = HERE / "flows" / "review.waldiez"

#: The fake provider's script for the review: the critic approves the second draft.
SCRIPT = {
    "Improve": "v1",  # shorter than every later key: the longest key wins
    "writer: v1": "too long",
    "critic: too long": "v2",
    "writer: v2": "Good now. APPROVED",
}


class Published:
    """Put in front of an agent's class: records what it publishes instead of sending it."""

    sent: ClassVar[list[tuple[str, JsonValue]]] = []

    async def publish(self, topic: str, payload: JsonValue, **_kwargs: object) -> None:
        Published.sent.append((topic, payload))


@pytest.fixture(autouse=True)
def fresh_published() -> None:
    Published.sent = []


def built(cls: type[Actor], *, options: JsonObject | None = None, model: bool = True) -> FlowAgent:
    """The agent, built by wactorz's plugin machinery with ``Published`` in front."""
    provider = FakeProvider(script=SCRIPT) if model else None
    actor = plugin_from(cls).build(llm_provider=provider, options=options, mixin=Published)
    assert isinstance(actor, FlowAgent)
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
    assert topics == {"waldiez/draft-review/turns"}
    events = [obj(p) for _t, p in Published.sent]
    assert len({str(e["run"]) for e in events}) == 1
    assert [e["speaker"] for e in turns()] == ["writer", "critic", "writer", "critic"]
    assert events[-1]["event"] == "end"


def test_a_built_class_tells_wactorz_what_the_flow_says() -> None:
    plugin = plugin_from(waldiez.build(REVIEW))
    assert (plugin.name, plugin.kind, plugin.autostart) == ("draft-review", "actor", True)
    assert (plugin.subscribes, plugin.publishes) == (("drafts/new",), ("drafts/reviewed",))
    assert plugin.description == "Improves a draft in a writer-critic conversation."
    assert plugin.input_schema["required"] == ["text"]
    agent = built(waldiez.build(REVIEW))
    assert (agent.spec.concurrency, agent.spec.subscribes) == (2, ("drafts/new",))
    assert agent.events_topic == events_topic("draft-review") == "waldiez/draft-review/turns"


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
    assert built(cls).spec.requires == {"packages": ["pydantic"], "ram_mb": 64}


def test_a_built_agent_runs_only_its_own_flow() -> None:
    with pytest.raises(FlowOptionError, match="draft-review runs its own flow"):
        _ = built(waldiez.build(REVIEW), options={"flow": read(REVIEW)})


def test_what_the_native_engine_cannot_run_is_refused_up_front() -> None:
    with pytest.raises(FlowError, match="native engine does not run yet") as caught:
        _ = waldiez.build(HERE / "flows" / "support.waldiez")(llm_provider=FakeProvider())
    assert "/participants/supervisor: human participants" in str(caught.value)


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


async def test_input_that_breaks_the_schema_is_answered_not_run() -> None:
    agent = built(waldiez.build(REVIEW))
    output = await call(agent, {"id": 7})
    expected = ["'text' is a required property", "7 is not of type 'string'"]
    assert output == {"error": {"input": expected}}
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


def test_the_feed_says_which_flow_is_running() -> None:
    agent = built(waldiez.build(REVIEW))
    described = agent._current_task_description()  # noqa: SLF001  # pyright: ignore[reportPrivateUsage] - wactorz's hook
    assert described == "running flow 'Draft review'"


# ── data: the flow runner ─────────────────────────────────────────────────────


async def test_the_flow_runner_runs_the_flow_a_spawn_hands_it() -> None:
    runner = built(FlowRunner, options={"flow": read(REVIEW)})
    assert (runner.name, runner.spec.publishes) == ("draft-review", "drafts/reviewed")
    named = plugin_from(FlowRunner).build(
        name="desk-1", llm_provider=FakeProvider(), options={"flow": read(REVIEW)}
    )
    assert named.name == "desk-1"
    assert await call(runner, {"id": "d", "text": "a draft"}) == {"id": "d", "text": "v2"}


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
    class Strict(FlowRunner):
        POLICY: ClassVar[DataPathPolicy] = DataPathPolicy(actor_allowlist=frozenset())

    raw = read(REVIEW)
    put(raw, "participants.helper", {"kind": "agent", "name": "helper", "actor": "uptime"})
    append(raw, "conversations.review.participants", "helper")
    with pytest.raises(FlowError, match="not in this flow runner's allowlist"):
        _ = built(Strict, options={"flow": raw})


def test_topics_may_be_none_one_or_many() -> None:
    raw = read(REVIEW)
    del obj(raw["agent"])["subscribes"]
    del obj(raw["agent"])["publishes"]
    plugin = plugin_from(waldiez.build(raw))
    assert (plugin.subscribes, plugin.publishes) == ((), ())
    put(raw, "agent.subscribes", ["drafts/new", "drafts/urgent"])
    assert plugin_from(waldiez.build(raw)).subscribes == ("drafts/new", "drafts/urgent")
