# SPDX-License-Identifier: Apache-2.0
"""``waldiez run``: a flow run once, here, on wactorz's fake provider, at a terminal."""

import asyncio
import contextlib
import io
import json
import os
import sys
from collections.abc import AsyncGenerator, Coroutine
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, cast

import pytest
from typer.testing import CliRunner
from typing_extensions import override
from wactorz.agents.llm.providers.fake import FakeProvider
from wactorz.client import RejectedError
from wactorz.config import CONFIG
from wactorz.llm_factory import ProviderUnavailableError

import waldiez.cli.run
import waldiez.local
from tests.conftest import put, read
from tests.test_agent import REVIEW
from waldiez.agent import InvalidInputError
from waldiez.cli import app
from waldiez.cli.terminal import NoInputError, TerminalOperator, read_line
from waldiez.engine.native import Question
from waldiez.flow import FlowError
from waldiez.follow import FollowError, Following
from waldiez.launch import Launch, Launched, LaunchError
from waldiez.local import LocalRunError, prepare, run_local

if TYPE_CHECKING:
    from pydantic import JsonValue

    from waldiez.flow.model import JsonObject
    from waldiez.follow import PauseHandler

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
    code, out, err = run(str(REVIEW), "--llm", "fake", "-i", '{"id": "d1"}')
    assert code == 1
    assert out == ""
    assert err == (
        "model: fake\n"
        f"{REVIEW}: the input breaks the flow's input_schema: 'text' is a required property\n"
    )


def test_a_failed_run_exits_1(tmp_path: Path) -> None:
    raw = read(REVIEW)
    # A reply the fake makes no object for: its own words, which match no schema.
    digits: JsonObject = {
        "type": "object",
        "required": ["ok"],
        "properties": {"ok": {"pattern": "^[0-9]+$"}},
    }
    put(raw, "participants.critic.response_schema", digits)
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


@pytest.mark.parametrize("fits", [True, False])
async def test_a_run_closes_its_models_however_it_ends(tmp_path: Path, *, fits: bool) -> None:
    class Closes(FakeProvider):
        closed: int = 0

        @override
        async def aclose(self) -> None:
            self.closed += 1

    raw = read(REVIEW)
    put(raw, "models.other", {"provider": "ollama", "model": "small"})
    put(raw, "participants.critic.model", "other")
    prepared = prepare(written(tmp_path, raw), llm="fake")
    system, other = Closes(), Closes(script={"Clean draft, done.": "APPROVED"})
    prepared.system, prepared.models["other"] = system, other

    async def heard(_event: object) -> None:
        pass

    if fits:
        _ = await run_local(prepared, {"id": "d", "text": "a draft"}, listener=heard)
    else:
        with pytest.raises(InvalidInputError):
            _ = await run_local(prepared, {}, listener=heard)
    assert (system.closed, other.closed) == (1, 1)


def test_a_provider_that_gives_no_model_is_said() -> None:
    code, _out, err = run(str(REVIEW), "--llm", "nope")
    assert code == 1
    assert "provider 'nope' gives none: " in err
    with pytest.raises(LocalRunError, match="gives none: it is none"):
        _ = prepare(REVIEW, llm="none")


def test_a_provider_not_installed_says_what_to_install_and_how_to_choose_another(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def missing(_provider: str, _model: str | None) -> object:
        raise ImportError

    monkeypatch.setattr(waldiez.local, "create_provider", missing)
    with pytest.raises(LocalRunError) as caught:
        _ = prepare(REVIEW, llm="anthropic")
    said = str(caught.value)
    assert 'its package is not installed (pip install "wactorz[anthropic]")' in said
    assert said.endswith(waldiez.local.CHOOSING_A_MODEL)
    assert "--llm fake" in said


def test_a_model_whose_key_is_not_set_is_refused_before_the_run(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def made(_provider: str, _model: str | None) -> FakeProvider:
        return FakeProvider()  # as Anthropic's client: made without a key

    monkeypatch.setattr(waldiez.local, "create_provider", made)
    monkeypatch.setattr(waldiez.local, "CONFIG", replace(CONFIG, llm_api_key=""))
    for variable in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
        monkeypatch.setenv(variable, "")
    with pytest.raises(LocalRunError) as caught:
        _ = prepare(REVIEW, llm="Anthropic ")
    said = str(caught.value)
    assert "(ANTHROPIC_API_KEY or ANTHROPIC_AUTH_TOKEN or LLM_API_KEY)" in said
    assert said.endswith(waldiez.local.CHOOSING_A_MODEL)

    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "a token")
    assert prepare(REVIEW, llm="anthropic").system is not None
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "")
    monkeypatch.setattr(waldiez.local, "CONFIG", replace(CONFIG, llm_api_key="a key"))
    assert prepare(REVIEW, llm="anthropic").system is not None


def test_a_client_that_refuses_to_be_built_is_said(monkeypatch: pytest.MonkeyPatch) -> None:
    def refused(_provider: str, _model: str | None) -> object:
        raise RuntimeError("Missing credentials")  # noqa: EM101, TRY003  # as OpenAI's client

    monkeypatch.setattr(waldiez.local, "create_provider", refused)
    with pytest.raises(LocalRunError, match="'openai' gives none: Missing credentials"):
        _ = prepare(REVIEW, llm="openai")


def test_the_flows_other_models_are_made_or_said(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    raw = read(REVIEW)
    put(raw, "models.other", {"provider": "ollama", "model": "small"})
    put(raw, "participants.critic.model", "other")
    path = written(tmp_path, raw)
    assert list(prepare(path, llm="ollama").models) == ["other"]

    def refused(provider: str, _model: str) -> object:
        raise ProviderUnavailableError.unknown(provider)

    monkeypatch.setattr(waldiez.local, "agent_provider", refused)
    with pytest.raises(FlowError) as caught:
        _ = prepare(path, llm="ollama")
    assert [p.pointer for p in caught.value.problems] == ["/models/other"]


def test_a_flow_with_only_other_models_needs_no_system_model(tmp_path: Path) -> None:
    raw = read(REVIEW)
    put(raw, "models.default", {"provider": "ollama", "model": "small"})
    assert prepare(written(tmp_path, raw), llm="nope").system is None


def test_the_models_a_run_may_call_are_said_first(tmp_path: Path) -> None:
    raw = read(REVIEW)
    put(raw, "models.other", {"provider": "ollama", "model": "small"})
    put(raw, "participants.critic.model", "other")
    path = written(tmp_path, raw)
    assert prepare(path, llm=" Ollama ", model="big").calls == ["ollama big", "ollama small"]
    assert prepare(path, llm="fake", model="big").calls == ["fake"]
    # Said before anything is called: the input here is refused.
    _code, _out, err = run(str(REVIEW), "--llm", "ollama", "--model", "big", "-i", '{"id": "d1"}')
    assert err.startswith("model: ollama big\n")


def test_a_flow_that_calls_no_model_says_none(tmp_path: Path) -> None:
    raw = read(REVIEW)
    for name in ("writer", "critic"):
        put(raw, f"participants.{name}", {"kind": "human", "name": name})
    _code, _out, err = run(str(written(tmp_path, raw)), "--llm", "nope", "-i", "hi", given="")
    assert "model:" not in err


def test_warnings_are_said_unless_json(tmp_path: Path) -> None:
    raw = read(REVIEW)
    put(raw, "agent.schedule_input", {"text": "x"})
    path = str(written(tmp_path, raw))
    _code, _out, err = run(path, "--llm", "fake", "-i", "hi")
    assert err == (
        "warning: /agent/schedule_input: ignored: the agent has no schedule\nmodel: fake\n"
    )
    assert run(path, "--llm", "fake", "-i", "hi", "--json")[2] == ""


def test_a_person_answers_by_number_or_name(tmp_path: Path) -> None:
    path = str(with_editor(tmp_path, options=["approved", "revise"]))
    code, out, _err = run(path, "--llm", "fake", "-i", "hi", given="3\nrevise\nAPPROVED\n")
    assert code == 0
    assert "  1. approved\n  2. revise\n" in out
    assert "  one of 1 to 2, or an option's name\n" in out
    # Typed answers are not echoed here, so a prompt and the next line share one.
    assert [
        line.removeprefix("Pick 1 to 2, or a name: ") for line in out.splitlines() if "── " in line
    ] == [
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


async def test_lines_that_arrive_together_are_read_one_at_a_time(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    readable, writable = os.pipe()
    with os.fdopen(readable) as stream:
        monkeypatch.setattr(sys, "stdin", stream)
        with os.fdopen(writable, "w") as writer:
            _ = writer.write("first\nsecond\nno end")
            writer.flush()
            # Open still, with nothing more in it: what waits for more would wait for ever.
            async with asyncio.timeout(5):
                assert [await read_line(""), await read_line("")] == ["first\n", "second\n"]
        assert [await read_line(""), await read_line("")] == ["no end", ""]


@dataclass
class There:
    """What `waldiez run --wactorz` was given, with `launched` and `follow` faked."""

    done: "JsonObject"
    refuse: Exception | None = None
    launches: list[Launch] = field(default_factory=list[Launch])
    followed: list[tuple["JsonObject", Following]] = field(default_factory=list)

    @contextlib.asynccontextmanager
    async def launched(self, source: Path, how: Launch) -> AsyncGenerator[Launched]:
        self.launches.append(how)
        if isinstance(self.refuse, LaunchError):
            raise self.refuse
        yield Launched("http://127.0.0.1:1", "draft-review", source)

    async def follow(self, _running: Launched, given: "JsonObject", how: Following) -> "JsonObject":
        self.followed.append((given, how))
        if self.refuse is not None:
            raise self.refuse
        await how.listener({"event": "turn", "speaker": "writer", "text": "v1", "turn": 1})
        await how.listener(self.done)
        return self.done


def there(
    monkeypatch: pytest.MonkeyPatch, done: "JsonObject", refuse: Exception | None = None
) -> There:
    faked = There(done, refuse)
    monkeypatch.setattr(waldiez.cli.run, "launched", faked.launched)
    monkeypatch.setattr(waldiez.cli.run, "follow", faked.follow)
    return faked


SUCCESS: "JsonObject" = {"event": "done", "outcome": "success", "reason": "approved"}


def test_wactorz_runs_it_there_with_the_settings_given(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    faked = there(monkeypatch, SUCCESS)
    settings = tmp_path / "settings.env"
    _ = settings.write_text("FROM_FILE=1\nOVERRIDDEN=file\n", "utf-8")
    monkeypatch.setenv("OVERRIDDEN", "env")
    args = ["--wactorz", "--env-file", str(settings), "--llm", "ollama", "--model", "qwen"]
    code, out, _err = run(str(REVIEW), *args, "-i", "hi")
    assert code == 0
    assert out == "── writer (None, turn 1)\nv1\ndone: success (approved)\n"
    [how] = faked.launches
    assert (how.llm, how.model, how.cwd) == ("ollama", "qwen", tmp_path)
    assert (how.environ["FROM_FILE"], how.environ["OVERRIDDEN"]) == ("1", "env")
    [(given, following)] = faked.followed
    assert given == {"text": "hi"}
    assert following.at_pause is None


def test_wactorz_reads_a_dotenv_here(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    faked = there(monkeypatch, {"event": "done", "outcome": "failure", "reason": "max_turns"})
    monkeypatch.chdir(tmp_path)
    _ = (tmp_path / ".env").write_text("HERE=1\nEMPTY\n", "utf-8")
    code, out, _err = run(str(REVIEW), "--wactorz", "--json", "--step", "-i", "hi")
    assert code == 1  # it failed
    assert json.loads(out.splitlines()[-1])["outcome"] == "failure"
    assert faked.launches[0].environ["HERE"] == "1"
    assert faked.launches[0].cwd is None  # here
    assert "EMPTY" not in faked.launches[0].environ
    following = faked.followed[0][1]
    assert following.at_pause is not None
    monkeypatch.setattr(sys, "stdin", io.StringIO("g\ng\n"))

    told: list[str] = []

    class Told:
        async def view(self) -> "JsonValue":
            return {}

        async def tell(self, action: str, /) -> None:
            told.append(action)

    async def paused(at_pause: "PauseHandler") -> None:
        steering = Told()
        await at_pause({"event": "paused", "stop": {"kind": "start"}}, steering)
        await at_pause({"event": "paused"}, steering)  # a pause that says no stop

    asyncio.run(paused(following.at_pause))
    assert told == ["go", "go"]


@pytest.mark.parametrize(
    ("refuse", "said"),
    [
        (LaunchError("no broker"), ": cannot run on wactorz: no broker"),
        (RejectedError(400, "the input breaks the flow's input_schema"), "input_schema"),
        (FollowError.lost(), "lost the run's events"),
    ],
)
def test_wactorz_that_cannot_run_it_says_why(
    monkeypatch: pytest.MonkeyPatch, refuse: Exception, said: str
) -> None:
    _ = there(monkeypatch, SUCCESS, refuse)
    code, _out, err = run(str(REVIEW), "--wactorz", "-i", "hi")
    assert code == 1
    assert said in err


def test_without_input_the_text_the_flow_needs_is_asked_for() -> None:
    code, out, _err = run(str(REVIEW), "--llm", "fake", given="hi\n")
    assert code == 0
    assert out.startswith("The run's input, text: hi\n── writer (review, turn 1)\n")


def test_each_required_property_is_asked_as_its_type(tmp_path: Path) -> None:
    raw = read(REVIEW)
    schema: JsonValue = {
        "type": "object",
        "required": ["text", "count", "tags"],
        "properties": {
            "id": {"type": "string"},
            "text": {"type": "string", "description": "the draft"},
            "count": {"type": "integer"},
            "tags": {"type": "array"},
        },
    }
    put(raw, "agent.input_schema", schema)
    path = str(written(tmp_path, raw))
    code, out, err = run(path, "--llm", "fake", "--json", given="hi\n3\nnot json\n")
    assert code == 1  # 'not json' is no array: refused before it starts
    assert out == (
        "The run's input, text (the draft): hi\n"
        "The run's input, count: 3\n"
        "The run's input, tags: not json\n"
    )
    assert "'not json' is not of type 'array'" in err
    code, _out, _err = run(path, "--llm", "fake", "--json", given="hi\n3\n[1]\n")
    assert code == 0
    put(raw, "agent.input_schema", {"type": "object", "required": ["text"]})
    put(raw, "agent.output", {"text": "{result}"})
    code, out, _err = run(str(written(tmp_path, raw)), "--llm", "fake", given="hi\n")
    assert (code, out.splitlines()[0]) == (0, "The run's input, text: hi")


def test_a_flow_that_needs_no_input_asks_for_none(tmp_path: Path) -> None:
    raw = read(REVIEW)
    put(raw, "agent.input_schema", {"type": "object", "required": []})
    put(raw, "conversations.review.start.message", "Improve this draft:")
    code, out, _err = run(str(written(tmp_path, raw)), "--llm", "fake")
    assert code == 0
    assert out.startswith("── writer")


def test_ctrl_c_stops_the_run_in_a_line(monkeypatch: pytest.MonkeyPatch) -> None:
    def interrupted(coro: object) -> object:
        cast("Coroutine[object, object, object]", coro).close()
        raise KeyboardInterrupt

    monkeypatch.setattr(asyncio, "run", interrupted)
    code, _out, err = run(str(REVIEW), "--llm", "fake", "-i", "hi")
    assert (code, err) == (130, f"model: fake\n\n{REVIEW}: stopped\n")
    _ = there(monkeypatch, SUCCESS)
    code, _out, err = run(str(REVIEW), "--wactorz", "-i", "hi")
    assert (code, err) == (130, f"\n{REVIEW}: stopped\n")


def test_wactorz_refuses_a_flow_that_does_not_load(tmp_path: Path) -> None:
    raw = read(REVIEW)
    put(raw, "conversations.review.max_turns", 0)
    code, _out, err = run(str(written(tmp_path, raw)), "--wactorz")
    assert code == 1
    assert ": cannot run on wactorz: " in err
