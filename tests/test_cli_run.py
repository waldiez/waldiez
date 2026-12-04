# SPDX-License-Identifier: Apache-2.0
"""``waldiez run``: a flow run once, here, on wactorz's fake provider, at a terminal."""

import asyncio
import json
import os
import sys
from pathlib import Path
from typing import TYPE_CHECKING, cast

import pytest
from typer.testing import CliRunner
from wactorz.agents.llm.providers.fake import FakeProvider
from wactorz.llm_factory import ProviderUnavailableError

import waldiez.local
from tests.conftest import put, read
from tests.test_agent import REVIEW
from waldiez.cli import app
from waldiez.cli.terminal import NoInputError, TerminalOperator, read_line
from waldiez.engine.native import Question
from waldiez.flow import FlowError
from waldiez.local import LocalRunError, prepare, run_local

if TYPE_CHECKING:
    from pydantic import JsonValue

FLOWS = REVIEW.parent

#: The writer's draft for every start, and the critic's approval of it. The fake
#: answers by the longest key in the last message, so the critic's is the longer.
SCRIPT = {"draft:": "Clean draft, done.", "Clean draft, done.": "APPROVED"}


@pytest.fixture(autouse=True)
def fake_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_FAKE_SCRIPT", json.dumps(SCRIPT))


def written(tmp_path: Path, flow: object) -> Path:
    path = tmp_path / "flow.waldiez"
    _ = path.write_text(json.dumps(flow), "utf-8")
    return path


def run(*args: str, given: str | None = None) -> tuple[int, str, str]:
    result = CliRunner().invoke(app, ["run", *args], input=given)
    return result.exit_code, result.stdout, result.stderr


def with_editor(tmp_path: Path, **editor: "JsonValue") -> Path:
    """The review flow with a person, the editor, in the critic's place."""
    raw = read(REVIEW)
    put(raw, "participants.editor", {"kind": "human", "name": "editor", **editor})
    put(raw, "conversations.review.participants", ["writer", "editor"])
    put(raw, "conversations.review.routing.transitions.0.when.of.0.participant", "editor")
    return written(tmp_path, raw)


def test_a_flow_runs_here_with_its_turns_shown() -> None:
    code, out, _err = run(str(REVIEW), "--llm", "fake", "-i", '{"id": "d1", "text": "hi"}')
    assert code == 0
    assert out.splitlines()[:5] == [
        "── writer (review, turn 1)",
        "Clean draft, done.",
        "── critic (review, turn 2)",
        "APPROVED",
        "── review ended: approved (success)",
    ]
    assert out.splitlines()[5].startswith("done: success (approved, $0.0")
    assert json.loads("\n".join(out.splitlines()[6:])) == {"id": "d1", "text": "Clean draft, done."}


def test_json_prints_each_event_as_a_flow_agent_publishes_it() -> None:
    code, out, _err = run(str(REVIEW), "--llm", "fake", "--json", "-i", "hi")
    assert code == 0
    events = [cast("dict[str, JsonValue]", json.loads(line)) for line in out.splitlines()]
    assert [e["event"] for e in events] == ["speaking", "turn", "speaking", "turn", "end", "done"]
    assert events[-1]["output"] == {"id": None, "text": "Clean draft, done."}


@pytest.mark.parametrize("given", ["hi", "[1]", "not { json"])
def test_input_that_is_not_an_object_is_the_text(given: str) -> None:
    code, out, _err = run(str(REVIEW), "--llm", "fake", "--json", "-i", given)
    assert code == 0
    events = [cast("dict[str, JsonValue]", json.loads(line)) for line in out.splitlines()]
    assert events[-1]["outcome"] == "success"


def test_input_that_breaks_the_schema_runs_nothing() -> None:
    code, out, err = run(str(REVIEW), "--llm", "fake")
    assert code == 1
    assert out == ""
    assert (
        err
        == f"{REVIEW}: the input breaks the flow's input_schema: 'text' is a required property\n"
    )


def test_a_failed_run_exits_1(tmp_path: Path) -> None:
    raw = read(REVIEW)
    put(raw, "participants.critic.response_schema", {"type": "object", "required": ["ok"]})
    code, out, _err = run(str(written(tmp_path, raw)), "--llm", "fake", "-i", "hi")
    assert code == 1
    assert "done: failure" in out


def test_a_run_that_breaks_is_said_as_its_done_event(monkeypatch: pytest.MonkeyPatch) -> None:
    async def broken(*_args: object, **_kwargs: object) -> tuple[str, object]:
        raise ConnectionRefusedError

    monkeypatch.setattr(FakeProvider, "complete", broken)
    code, out, _err = run(str(REVIEW), "--llm", "fake", "-i", "hi")
    assert code == 1
    assert out == "done: error (ConnectionRefusedError: )\n"


def test_a_flow_that_asks_an_actor_cannot_run_here() -> None:
    code, _out, err = run(str(FLOWS / "support.waldiez"), "--llm", "fake")
    assert code == 1
    assert "an agent participant asks another wactorz actor" in err


def test_a_flow_that_does_not_load_cannot_run(tmp_path: Path) -> None:
    raw = read(REVIEW)
    put(raw, "conversations.review.max_turns", 0)
    code, _out, err = run(str(written(tmp_path, raw)), "--llm", "fake")
    assert code == 1
    assert ": cannot run: " in err
    assert "/conversations/review/max_turns" in err


def test_a_flow_the_native_engine_cannot_run_yet_is_refused(tmp_path: Path) -> None:
    raw = read(REVIEW)
    put(raw, "participants.critic.name", "writer")
    put(raw, "participants.editor", {"kind": "human", "name": "editor"})
    put(
        raw,
        "conversations.inner",
        {"participants": ["critic"], "start": {"speaker": "critic", "message": "-"}},
    )
    choose: JsonValue = {
        "kind": "choose",
        "among": ["writer", "critic"],
        "by": {"participant": "editor"},
    }
    put(
        raw,
        "conversations.review.routing.default",
        {"kind": "conversation", "conversation": "inner", "return_to": choose},
    )
    code, _out, err = run(str(written(tmp_path, raw)), "--llm", "fake")
    assert code == 1
    assert "the native engine does not run yet" in err
    assert "option 'writer' offered twice" in err


async def test_a_run_calls_the_flows_other_models(tmp_path: Path) -> None:
    raw = read(REVIEW)
    put(raw, "models.other", {"provider": "ollama", "model": "small"})
    put(raw, "participants.critic.model", "other")
    del cast("dict[str, JsonValue]", raw["agent"])["input_schema"]
    prepared = prepare(written(tmp_path, raw), llm="fake")
    approves = FakeProvider(script={"Clean draft, done.": "APPROVED"})
    prepared.models["other"] = approves

    async def heard(_event: object) -> None:
        pass

    outcome = await run_local(prepared, {}, listener=heard)
    assert outcome.failure is None
    assert len(approves.calls) == 1


def test_a_provider_that_gives_no_model_is_said() -> None:
    code, _out, err = run(str(REVIEW), "--llm", "nope")
    assert code == 1
    assert "provider 'nope' gives none: " in err
    with pytest.raises(LocalRunError, match="gives none: it is none"):
        _ = prepare(REVIEW, llm="none")


def test_the_flows_other_models_are_made_or_said(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    raw = read(REVIEW)
    put(raw, "models.other", {"provider": "ollama", "model": "small"})
    put(raw, "participants.critic.model", "other")
    path = written(tmp_path, raw)
    assert list(prepare(path, llm="fake").models) == ["other"]

    def refused(provider: str, _model: str) -> object:
        raise ProviderUnavailableError.unknown(provider)

    monkeypatch.setattr(waldiez.local, "agent_provider", refused)
    with pytest.raises(FlowError) as caught:
        _ = prepare(path, llm="fake")
    assert [p.pointer for p in caught.value.problems] == ["/models/other"]


def test_a_flow_with_only_other_models_needs_no_system_model(tmp_path: Path) -> None:
    raw = read(REVIEW)
    put(raw, "models.default", {"provider": "ollama", "model": "small"})
    assert prepare(written(tmp_path, raw), llm="nope").system is None


def test_warnings_are_said_unless_json(tmp_path: Path) -> None:
    raw = read(REVIEW)
    put(raw, "agent.schedule_input", {"text": "x"})
    path = str(written(tmp_path, raw))
    _code, _out, err = run(path, "--llm", "fake", "-i", "hi")
    assert err == "warning: /agent/schedule_input: ignored: the agent has no schedule\n"
    assert run(path, "--llm", "fake", "-i", "hi", "--json")[2] == ""


def test_a_person_answers_by_number_or_name(tmp_path: Path) -> None:
    path = str(with_editor(tmp_path, options=["approved", "revise"]))
    code, out, _err = run(path, "--llm", "fake", "-i", "hi", given="3\nrevise\nAPPROVED\n")
    assert code == 0
    assert "  1. approved\n  2. revise\n" in out
    assert "  one of 1 to 2, or an option's name\n" in out
    # Typed answers are not echoed here, so a prompt and the next line share one.
    assert [line.removeprefix("? ") for line in out.splitlines() if "── " in line] == [
        "── writer (review, turn 1)",
        "── editor (review, turn 2)",
        "── writer (review, turn 3)",
        "── editor (review, turn 4)",
        "── review ended: approved (success)",
    ]
    code, out, _err = run(path, "--llm", "fake", "-i", "hi", given="1\n")
    assert code == 0


def test_a_person_answers_in_words(tmp_path: Path) -> None:
    path = str(with_editor(tmp_path))
    code, out, _err = run(path, "--llm", "fake", "-i", "hi", given="\nlooks approved\n")
    assert code == 0
    assert "looks approved" in out


def test_the_input_ending_ends_the_run(tmp_path: Path) -> None:
    code, _out, err = run(str(with_editor(tmp_path)), "--llm", "fake", "-i", "hi", given="")
    assert code == 1
    assert err.endswith(": the input ended before the question was answered\n")


async def test_a_person_who_does_not_answer_in_time_is_not_waited_for() -> None:
    async def never(_prompt: str) -> str:
        await asyncio.sleep(10)
        return "late"

    question = Question("Approve?", ("yes", "no"), "", timeout_s=0.01)
    with pytest.raises(TimeoutError):
        _ = await TerminalOperator(never).ask(question)
    with pytest.raises(NoInputError):
        _ = await TerminalOperator(lambda _p: asyncio.sleep(0, "")).ask(question)


def test_step_holds_the_run_at_each_stop() -> None:
    code, out, _err = run(str(REVIEW), "--llm", "fake", "-i", "hi", "--step", given="s\ns\ns\n")
    assert code == 0
    assert "done: success" in out

    given = "v\nx\n\ng\n"  # view, a slip, Enter to step, then go
    code, out, _err = run(str(REVIEW), "--llm", "fake", "-i", "hi", "--step", given=given)
    assert code == 0
    paused = [line for line in out.splitlines() if "paused at the " in line]
    assert len(paused) == len(["", "g"])  # stepped, then went
    assert '"stop": {' in out  # viewed
    assert "  s, g, v or q\n" in out
    assert "done: success" in out


def test_step_quit_stops_the_run_and_no_input_lets_it_go() -> None:
    code, _out, err = run(str(REVIEW), "--llm", "fake", "-i", "hi", "--step", given="q\n")
    assert code == 1
    assert err.endswith(": stopped at a pause\n")
    code, out, _err = run(str(REVIEW), "--llm", "fake", "-i", "hi", "--step", given="")
    assert code == 0
    assert out.count("paused at the ") == 1


async def test_a_line_is_read_when_it_is_there(monkeypatch: pytest.MonkeyPatch) -> None:
    readable, writable = os.pipe()
    with os.fdopen(readable) as stream, os.fdopen(writable, "w") as writer:
        monkeypatch.setattr(sys, "stdin", stream)
        reading = asyncio.create_task(read_line("? "))
        await asyncio.sleep(0.01)
        assert not reading.done()  # the loop runs while it waits
        _ = writer.write("yes\n")
        writer.flush()
        assert await reading == "yes\n"
