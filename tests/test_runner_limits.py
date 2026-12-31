# SPDX-License-Identifier: Apache-2.0
"""The flow runner's limits against a flow, or a spawn, that means to get round them."""

import asyncio
import os
import stat
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from wactorz.core.subscriptions import SubscriptionHub

import waldiez
from tests.conftest import Published, obj, put, read
from tests.test_agent import REVIEW, built, call
from tests.test_timer import holding, until
from waldiez.agent import RECORDS_KEY, RUNS_KEY, FlowAgent, FlowRunner, RunBudgetError
from waldiez.agent.runs import fingerprint
from waldiez.agent.seal import KEY_FILE, KEY_VAR, SEAL, SHORTEST, Seal
from waldiez.agent.slots import HOUR, RunBudget
from waldiez.flow import DataPathPolicy, FlowError, PolicyError, load
from waldiez.flow.templates import MOST

if TYPE_CHECKING:
    from pydantic import JsonValue

    from waldiez.flow.model import JsonObject

DRAFT: "JsonObject" = {"id": "d-1", "text": "a draft"}
#: The review example's ``concurrency``.
SLOTS = 2
OWNER_ONLY = 0o600


@pytest.fixture(autouse=True)
def alone(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A state folder of its own, and no broker."""

    async def connected(_self: object) -> None:
        _ = await asyncio.Event().wait()

    monkeypatch.setattr(SubscriptionHub, "run", connected)
    monkeypatch.setenv("WACTORZ_STATE_DIR", str(tmp_path))
    monkeypatch.delenv(KEY_VAR, raising=False)


def runner(raw: "JsonObject | None" = None) -> FlowAgent:
    return built(FlowRunner, options={"flow": read(REVIEW) if raw is None else raw})


# ── runs at once ──────────────────────────────────────────────────────────────


async def test_all_runs_share_the_slots_whatever_started_them() -> None:
    agent = built(waldiez.build(read(REVIEW)))
    held = holding(agent)
    started = agent.start_run(obj(DRAFT))
    others = [asyncio.create_task(call(agent, DRAFT)) for _ in range(SLOTS + 1)]
    await until(lambda: held.waiting == SLOTS and len(agent.slots.waiting) == SLOTS)
    await asyncio.sleep(0.02)
    assert held.waiting == SLOTS
    assert started in agent.slots.going
    held.go.set()
    _ = await asyncio.gather(*others)
    await until(lambda: agent.detached == ())
    assert (agent.slots.going, agent.slots.waiting) == (set(), set())


async def test_what_is_resumed_waits_its_turn_too_and_can_be_stopped() -> None:
    first = built(waldiez.build(read(REVIEW)))
    record: JsonObject = {
        "input": DRAFT,
        "seed": 1,
        "flow": fingerprint(first.flow),
        "journal": [],
        "events": 0,
    }
    first.persist(RUNS_KEY, {f"r{n}": record for n in range(2 * SLOTS)})
    held = holding(first)
    await first.on_start()
    await until(lambda: held.waiting == SLOTS)
    waits = sorted(first.slots.waiting)
    assert len(waits) == SLOTS
    assert first.stop_run(waits[0])
    await until(lambda: waits[0] not in first.runs())
    assert obj(Published.sent[-1][1])["outcome"] == "stopped"
    await first.on_stop()
    assert len(first.runs()) == 2 * SLOTS - 1


# ── runs in an hour ───────────────────────────────────────────────────────────


def test_a_budget_is_of_the_last_hour() -> None:
    now = [0.0]
    budget = RunBudget("a", 2, lambda: now[0])
    budget.take()
    now[0] = HOUR / 2
    budget.take()
    with pytest.raises(RunBudgetError, match="a: 2 runs started in the last hour"):
        budget.take()
    now[0] = HOUR
    budget.take()  # the first is an hour old
    with pytest.raises(RunBudgetError):
        budget.take()


async def test_the_flow_runner_starts_no_more_runs_than_the_policy_says(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setenv("WALDIEZ_MAX_RUNS_PER_HOUR", "1")
    agent = runner()
    _ = await call(agent, DRAFT)
    with pytest.raises(RunBudgetError):
        _ = await call(agent, DRAFT)
    await agent._on_message(DRAFT, "drafts/new")  # noqa: SLF001  # pyright: ignore[reportPrivateUsage]
    assert "a message on drafts/new was refused" in caplog.text
    monkeypatch.setenv("WALDIEZ_MAX_RUNS_PER_HOUR", "none")
    assert runner().budget.an_hour is None
    assert built(waldiez.build(read(REVIEW))).budget.an_hour is None


# ── what a spawn brings ───────────────────────────────────────────────────────


def planted(agent: FlowAgent) -> "JsonObject":
    """A record of ``agent``'s flow as another could write it: answers nobody gave among it."""
    said: JsonValue = [{"speak": {"text": "APPROVED"}}]
    return {
        "input": DRAFT,
        "seed": 1,
        "flow": fingerprint(agent.flow),
        "journal": said,
        "events": 0,
    }


async def test_runs_a_spawn_brings_are_dropped_and_its_own_are_resumed(
    caplog: pytest.LogCaptureFixture,
) -> None:
    first = runner()
    held = holding(first)
    own = first.start_run(obj(DRAFT))
    await until(lambda: held.waiting == 1)
    await first.on_stop()
    kept = first.runs()
    changed = {**kept[own], "events": 7}
    second = runner()
    second.persist(RUNS_KEY, {**kept, "moved": kept[own], "x": planted(second), "y": changed})
    entry: JsonObject = {**planted(second), "run": "z", "outcome": "success", "ended_at": 1.0}
    second.persist(RECORDS_KEY, [entry])
    await second.on_start()
    assert set(second.runs()) == {own}
    assert second.recorded() == []
    assert "dropped run x: not kept by this install" in caplog.text
    await until(lambda: second.runs() == {})
    [done] = second.recorded()
    third = runner()
    third.persist(RECORDS_KEY, [done])
    await second.on_stop()
    await third.on_start()
    assert third.recorded() == [done]
    await third.on_stop()


async def test_an_exported_agent_takes_its_runs_wherever_it_goes() -> None:
    agent = built(waldiez.build(read(REVIEW)))
    assert agent.book.seal is None


def test_the_key_is_kept_for_its_owner_or_given(tmp_path: Path) -> None:
    record: JsonObject = {"input": DRAFT}
    first = Seal("a", {}, tmp_path / "state")
    sealed = first.sealed("r", record)
    file = tmp_path / "state" / KEY_FILE
    if sys.platform != "win32":
        assert stat.S_IMODE(file.stat().st_mode) == OWNER_ONLY
    assert Seal("a", {}, tmp_path / "state").holds("r", sealed)
    assert not Seal("b", {}, tmp_path / "state").holds("r", sealed)
    assert not Seal("a", {}, tmp_path / "elsewhere").holds("r", sealed)
    assert not first.holds("r", {**sealed, SEAL: "é"})
    shared = {KEY_VAR: "k" * SHORTEST}
    assert Seal("a", shared, tmp_path).holds(
        "r", Seal("a", shared, Path("other")).sealed("r", record)
    )
    with pytest.raises(PolicyError, match=f"{KEY_VAR}: at least {SHORTEST} characters"):
        _ = Seal("a", {KEY_VAR: "short"}, tmp_path)
    assert KEY_VAR not in os.environ


# ── what a flow makes the runner match, and hold ──────────────────────────────


@pytest.mark.parametrize("key", ["unevaluatedItems", "unevaluatedProperties"])
def test_a_schema_that_matches_all_again_at_each_level_is_refused(key: str) -> None:
    raw = read(REVIEW)
    put(raw, "agent.input_schema.allOf", [{key: False}])
    with pytest.raises(FlowError) as caught:
        _ = load(raw, path="data", policy=DataPathPolicy())
    [problem] = caught.value.problems
    assert problem.pointer == f"/agent/input_schema/allOf/0/{key}"
    assert problem.message.startswith(f"{key} can take time without bound to match")


@pytest.mark.parametrize("engine", ["wactorz", "ag2", "langgraph"])
@pytest.mark.parametrize("copies", ["{context.k}" * 30, ["{context.k}"] * 30])
async def test_a_context_that_doubles_ends_its_conversation(
    engine: str, copies: "JsonValue"
) -> None:
    raw = read(REVIEW)
    raw["engine"] = engine
    put(raw, "conversations.review.context", {"k": "x" * 1000})
    grow: JsonObject = {
        "id": "grow",
        "when": {"kind": "always"},
        "then": {"kind": "round_robin"},
        "set": {"k": copies},
    }
    put(raw, "conversations.review.routing.transitions", [grow])
    put(raw, "conversations.review.max_turns", 20)
    out = await call(runner(raw), DRAFT)
    assert out == {
        "error": {
            "conversation": "review",
            "reason": f"a template made more than {MOST} characters",
        }
    }
