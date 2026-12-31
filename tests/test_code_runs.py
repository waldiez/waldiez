# SPDX-License-Identifier: Apache-2.0
"""Runs of the code a flow is exported as: each tells what the native engine does."""

from pathlib import Path
from typing import TYPE_CHECKING, cast

import pytest

from tests.ag2_scripted import Line, scripted
from tests.clock import on_a_jumping_clock
from tests.conftest import obj, put
from tests.flow_code import CODE, Code
from tests.test_ag2 import PERSON, doc, turns
from tests.test_ag2_runs import SHORT, SLOW, calling, losing_its_deadline, picking
from tests.test_ag2_turns import CALLED_T, SCHEMA, with_checker
from waldiez.engine.native.runtime import MAX_TOOL_ROUNDS, REPLY_RETRIES
from waldiez.flow.model import JsonObject

if TYPE_CHECKING:
    from pydantic import JsonValue

    from waldiez.engine.engines import EngineName

#: The tool ``t``: a function beside the flow.
LOOK = '''"""Looks things up."""


def lookup(q: str) -> object:
    """Look it up."""
    if q == "bad":
        raise ValueError("no such thing")
    return q.removeprefix("say ") if q.startswith("say ") else {"found": q}


async def later(q: str) -> str:
    """Look it up, later."""
    return q


def promised(q: str) -> object:
    """Return what is still to be waited for."""
    return later(q)
'''
TOOL: JsonObject = {"kind": "module", "ref": "look:lookup"}


@pytest.fixture(name="code", params=CODE)
def _code(request: pytest.FixtureRequest) -> Code:
    """The code of each framework."""
    return Code(cast("EngineName", request.param))


@pytest.fixture(name="origin")
def _origin(tmp_path: Path) -> Path:
    """A folder with the tool's module."""
    folder = tmp_path / "flow"
    folder.mkdir()
    _ = (folder / "look.py").write_text(LOOK, "utf-8")
    return folder


# ── sub-conversations, sequences and deadlines ────────────────────────────────


@pytest.mark.parametrize(
    "return_to",
    [
        None,
        {"kind": "participant", "participant": "critic"},
        {"kind": "round_robin"},
        {"kind": "stay"},
        {"kind": "initiator"},
        {"kind": "terminate", "reason": "called", "outcome": "failure"},
        {"kind": "conversation", "conversation": "d", "writes": "again"},
    ],
    ids=["caller", "participant", "round_robin", "stay", "initiator", "terminate", "another"],
)
async def test_a_sub_conversation_returns(
    code: Code, return_to: JsonObject | None, tmp_path: Path
) -> None:
    then: JsonObject = {"kind": "conversation", "conversation": "d", "writes": "check"}
    if return_to is not None:
        then["return_to"] = return_to
    lines: dict[str, list[Line]] = {"writer": ["v1", "v2"], "critic": ["ok", "fine", "good"]}
    _, events = await code.same_as_native(calling(then), tmp_path / "out", lines)
    assert any(e.get("depth") == 1 for e in events)


async def test_a_sub_conversation_has_its_message_and_a_set(code: Code, tmp_path: Path) -> None:
    then: JsonObject = {"kind": "conversation", "conversation": "d", "message": "about {last.text}"}
    raw = calling(then)
    put(raw, "conversations.c.routing.transitions.0.set", {"asked": "{last.speaker}"})
    lines: dict[str, list[Line]] = {"writer": ["v1", "v2"], "critic": ["ok", "fine"]}
    run, _ = await code.same_as_native(raw, tmp_path / "out", lines)
    assert str(run.llms["critic"].calls[0][-1]["content"]).endswith("about v1")
    said = str(run.llms["writer"].calls[-1])
    assert "Check: ok" in said.replace("[", "").replace("]", "")


async def test_a_failed_sub_conversation_fails_its_caller_and_the_run(
    code: Code, tmp_path: Path
) -> None:
    end: JsonObject = {"kind": "terminate", "reason": "no", "outcome": "failure"}
    raw = calling(
        {"kind": "conversation", "conversation": "d"}, routing={"transitions": [], "default": end}
    )
    _, events = await code.same_as_native(
        raw, tmp_path / "out", {"writer": ["v1"], "critic": ["bad"]}
    )
    assert events[-1]["output"] == {"error": {"conversation": "c", "reason": "d: no"}}


async def test_a_sequence_and_the_runs_turn_cap_across_it(code: Code, tmp_path: Path) -> None:
    raw = calling({"kind": "conversation", "conversation": "d"})
    raw["agent"] = {"name": "x", "entry": "d", "then": ["c"], "max_run_turns": 3}
    _, events = await code.same_as_native(
        raw, tmp_path / "out", {"writer": ["v1"], "critic": ["ok"]}
    )
    assert events[-1]["reason"] == "max_run_turns"


@on_a_jumping_clock
async def test_a_deadline_ends_its_conversation_and_the_one_it_runs(
    code: Code, tmp_path: Path
) -> None:
    raw = calling({"kind": "conversation", "conversation": "d"}, timeout_s=SHORT * 2)
    put(raw, "conversations.c.timeout_s", SHORT)
    lines: dict[str, list[Line]] = {"writer": ["v1"], "critic": [{"text": "late", "wait": SLOW}]}
    _, events = await code.same_as_native(raw, tmp_path / "out", lines)
    ends = [(e["conversation"], e["reason"]) for e in events if e["event"] == "end"]
    assert ends == [("d", "timeout"), ("c", "timeout")]


@on_a_jumping_clock
async def test_a_summary_is_written_and_has_a_deadline_of_its_own(
    code: Code, tmp_path: Path
) -> None:
    raw = calling({"kind": "terminate", "reason": "done"}, timeout_s=SLOW)
    summary: JsonObject = {"model": "critic", "prompt": "Sum up {input.text}."}
    put(raw, "conversations.c.result", {"from": "summary", "summary": summary})
    lines: dict[str, list[Line]] = {"writer": ["v1"], "critic": ["a summary"]}
    run, events = await code.same_as_native(raw, tmp_path / "out", lines)
    assert events[-2]["result"] == "a summary"
    assert run.llms["critic"].prompts == ["Sum up bees."]
    silent: dict[str, list[Line]] = {"writer": ["v1"], "critic": [""]}
    _, events = await code.same_as_native(raw, tmp_path / "silent", silent)
    assert events[-2]["result"] == ""
    put(raw, "conversations.c.timeout_s", SHORT)
    late: dict[str, list[Line]] = {"writer": ["v1"], "critic": [{"text": "s", "wait": SLOW}]}
    _, events = await code.same_as_native(raw, tmp_path / "late", late)
    assert events[-1]["reason"] == "the summary took longer than timeout_s"


async def test_what_breaks_in_a_turn_or_a_summary_stops_the_run(code: Code, tmp_path: Path) -> None:
    raw = calling({"kind": "terminate", "reason": "done"})
    put(raw, "conversations.c.timeout_s", SLOW)
    run = scripted(raw, {})
    run.llms["writer"].problem = TimeoutError()  # the model's, not the conversation's
    with pytest.raises(TimeoutError):
        _ = await code.run(run, tmp_path / "turn", {"text": "x"})
    put(raw, "conversations.c.result", {"from": "summary", "summary": {"model": "critic"}})
    run = scripted(raw, {"writer": ["v1"]})
    run.llms["critic"].problem = TimeoutError()
    with pytest.raises(TimeoutError):
        _ = await code.run(run, tmp_path / "summary", {"text": "x"})


# ── picks ─────────────────────────────────────────────────────────────────────


def _picking(
    by: JsonObject, among: list[str] | None = None, prompt: str | None = None
) -> JsonObject:
    """A pick ``by`` one of those AG2 code can ask."""
    raw = picking(by, among)
    put(raw, "tools", {"t": TOOL})
    _ = obj(raw["participants"]).pop("desk")  # a wactorz agent
    if prompt is not None:
        put(raw, "conversations.c.routing.default.prompt", prompt)
    return raw


@pytest.mark.parametrize("prompt", [None, "After {last.speaker}?"], ids=["unasked", "asked"])
@pytest.mark.parametrize(
    ("by", "among"),
    [
        ({"model": "judge"}, None),
        ({"participant": "critic"}, None),
        ({"participant": "pat"}, None),
        ({"participant": "fn"}, None),
        ({"random": True}, ["critic"]),
    ],
    ids=["model", "a-model-participant", "a-person", "a-function", "random"],
)
async def test_a_pick_is_made(  # noqa: PLR0913, PLR0917  # what picks, and where it is tried
    code: Code,
    by: JsonObject,
    among: list[str] | None,
    prompt: str | None,
    tmp_path: Path,
    origin: Path,
) -> None:
    lines: dict[str, list[Line]] = {"writer": ["v1"], "critic": ["critic", "ok"], "pat": ["Critic"]}
    raw = _picking(by, among, prompt)
    _, events = await code.same_as_native(
        raw, tmp_path / "out", lines, {"judge": ["critic"]}, origin=origin
    )
    assert [speaker for speaker, _ in turns(events)] == ["writer", "critic"]


async def test_a_pick_is_asked_in_the_same_words(code: Code, tmp_path: Path, origin: Path) -> None:
    raw = _picking({"model": "judge"}, prompt="After {last.speaker}?")
    native = scripted(raw, {"writer": ["v1"]}, {"judge": ["critic"]})
    _ = await native.native().run({"text": "bees"})
    run = scripted(raw, {"writer": ["v1"]}, {"judge": ["critic"]})
    _ = await code.run(run, tmp_path / "out", {"text": "bees"}, origin)
    assert run.pickers["judge"].prompts == native.pickers["judge"].prompts
    assert run.pickers["judge"].calls == native.pickers["judge"].calls


@pytest.mark.parametrize(
    "said", [["**Critic**"], ["the Critic!"], ["critic, not writer", "critic"], ["", "", "critic"]]
)
async def test_a_pick_is_read_as_the_engine_reads_it_or_asked_again(
    code: Code, said: list[str], tmp_path: Path, origin: Path
) -> None:
    raw = _picking({"model": "judge"}, ["critic", "writer"])
    lines: dict[str, list[Line]] = {"writer": ["v1"], "critic": ["ok"]}
    _, events = await code.same_as_native(
        raw, tmp_path / "out", lines, {"judge": said}, origin=origin
    )
    assert [speaker for speaker, _ in turns(events)] == ["writer", "critic"]


async def test_a_pick_that_cannot_be_made_or_is_no_candidate(
    code: Code, tmp_path: Path, origin: Path
) -> None:
    raw = _picking({"model": "judge"})
    for n, said in enumerate(("pat", "")):
        _, events = await code.same_as_native(
            raw, tmp_path / str(n), {"writer": ["v1"]}, {"judge": [said]}, origin=origin
        )
        assert events[-1]["outcome"] == "failure"

    async def no_answer(_question: object, /) -> str:
        raise TimeoutError

    silent = scripted(_picking({"participant": "pat"}), {"writer": ["v1"]})
    silent.people.ask = no_answer  # type: ignore[method-assign]
    events = await code.run(silent, tmp_path / "silent", {"text": "x"}, origin)
    assert events[-1]["reason"] == "Pat did not answer"


async def test_a_sub_conversation_returns_to_a_pick(code: Code, tmp_path: Path) -> None:
    choose: JsonObject = {"kind": "choose", "among": ["critic"], "by": {"model": "judge"}}
    raw = calling({"kind": "conversation", "conversation": "d", "return_to": choose})
    lines: dict[str, list[Line]] = {"writer": ["v1", "v2"], "critic": ["ok", "fine"]}
    run, _ = await code.same_as_native(raw, tmp_path / "out", lines, {"judge": ["critic"]})
    assert run.pickers["judge"].prompts != []


async def test_participants_of_one_name_speak_as_natively(code: Code, tmp_path: Path) -> None:
    raw = doc({"transitions": [], "default": {"kind": "round_robin"}}, max_turns=3)
    put(raw, "participants.critic.name", "Writer")
    lines: dict[str, list[Line]] = {"writer": ["v1", "v2"], "critic": ["ok"]}
    run, events = await code.same_as_native(raw, tmp_path / "out", lines)
    assert [speaker for speaker, _ in turns(events)] == ["writer", "critic", "writer"]
    assert "Writer_" not in str(run.llms["writer"].calls[-1])


# ── turns ─────────────────────────────────────────────────────────────────────


def _with_tool() -> JsonObject:
    raw = doc(CALLED_T)
    put(raw, "tools", {"t": TOOL})
    put(raw, "participants.writer.tools", ["t"])
    return raw


async def test_a_model_calls_the_flows_tools_and_is_routed_on_them(
    code: Code, tmp_path: Path, origin: Path
) -> None:
    calls: list[JsonValue] = [["t", {"q": "bees"}], ["t", {"q": "bad"}]]
    lines: list[Line] = [{"text": "", "calls": calls}, {"text": "bees are found"}]
    run, events = await code.same_as_native(
        _with_tool(), tmp_path / "out", {"writer": lines}, origin=origin
    )
    assert events[-1]["reason"] == "looked"
    assert run.llms["writer"].offered == [["t"], ["t"]]
    found, failed = run.llms["writer"].calls[1][-2:]
    assert "bees" in str(found["content"])  # as JSON, on a provider's own client
    assert (failed["is_error"], "no such thing" in str(failed["content"])) == (True, True)


async def test_a_model_that_keeps_calling_tools_is_stopped(
    code: Code, tmp_path: Path, origin: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if code.engine == "ag2":  # its scripted models are the engine's, which has the limit too
        monkeypatch.setattr("waldiez.engine.ag2.models.MAX_TOOL_ROUNDS", 2 * MAX_TOOL_ROUNDS)
    lines: list[Line] = [{"text": "still looking", "calls": [["t", {"q": "x"}]]}]
    run, events = await code.same_as_native(
        _with_tool(), tmp_path / "out", {"writer": lines}, origin=origin
    )
    assert len(run.llms["writer"].prompts) == MAX_TOOL_ROUNDS
    assert turns(events) == []
    assert "was still calling tools at its 10th reply" in str(events[-1]["reason"])


@pytest.mark.parametrize("function", ["lookup", "later", "promised"])
async def test_a_step_calls_its_function(
    code: Code, function: str, tmp_path: Path, origin: Path
) -> None:
    raw = with_checker(CALLED_T)
    put(raw, "tools", {"t": {"kind": "module", "ref": f"look:{function}"}})
    for n, said in enumerate(("bees", "say 5", "say ")):
        run = scripted(raw, {"writer": [said]})
        events = await code.run(run, tmp_path / str(n), {"text": "x"}, origin)
        assert events[-1]["outcome"] == "success"
        if function == "lookup":
            _ = await code.same_as_native(
                raw, tmp_path / f"n{n}", {"writer": [said]}, origin=origin
            )


async def test_a_structured_reply_is_asked_again_until_it_matches(
    code: Code, tmp_path: Path
) -> None:
    raw = doc({"transitions": [], "default": {"kind": "terminate", "reason": "one"}})
    put(raw, "participants.writer.response_schema", SCHEMA)
    put(raw, "participants.writer.writes", "count")
    lines: list[Line] = ["not json", 'Here: {"n": 2}']
    run, events = await code.same_as_native(raw, tmp_path / "out", {"writer": lines})
    native = scripted(raw, {"writer": lines})
    _ = await native.native().run({"text": "bees"})
    assert events[-2]["context"] == {"count": {"n": 2}}
    assert run.llms["writer"].prompts == native.llms["writer"].prompts
    nan: list[Line] = ['{"n": NaN}', '{"n": 3}']  # which JSON does not have
    _, events = await code.same_as_native(raw, tmp_path / "nan", {"writer": nan})
    assert events[-2]["result"] == {"n": 3}


async def test_a_structured_reply_that_never_matches_fails(code: Code, tmp_path: Path) -> None:
    raw = doc({"transitions": [], "default": {"kind": "round_robin"}})
    many: JsonObject = {f"p{n}": {"type": "integer"} for n in range(7)}
    put(raw, "participants.writer.response_schema", {**SCHEMA, "properties": many})
    reply: JsonObject = dict.fromkeys(many, "two")
    lines: list[Line] = ["", str(reply).replace("'", '"')]
    run, events = await code.same_as_native(raw, tmp_path / "out", {"writer": lines})
    assert events[-1]["outcome"] == "failure"
    assert str(events[-1]["reason"]).endswith("(and 3 more)")
    assert len(run.llms["writer"].prompts) == 1 + REPLY_RETRIES


async def test_a_person_hands_off_and_finishes_by_the_options_offered(
    code: Code, tmp_path: Path
) -> None:
    raw = doc({"transitions": [], "default": {"kind": "round_robin"}}, max_turns=6)
    handoffs: JsonObject = {"to": ["writer"], "finish": True}
    critic: JsonObject = {**PERSON, "prompt": "After {last.text}?", "handoffs": handoffs}
    put(raw, "participants.critic", critic)
    lines: dict[str, list[Line]] = {
        "writer": ["v1", "v2"],
        "critic": ["Hand off to Writer", "Finish"],
    }
    run, events = await code.same_as_native(raw, tmp_path / "out", lines)
    assert events[-2]["reason"] == "finish"
    assert run.people.questions[0].options == ("Hand off to Writer", "Finish")
    own: JsonObject = {**PERSON, "options": ["Finish"], "handoffs": {"to": []}}  # theirs wins
    put(raw, "participants.critic", own)
    _, events = await code.same_as_native(raw, tmp_path / "own", lines)
    assert ("critic", "Finish") in turns(events)


async def test_a_model_hands_off_only_to_whom_it_may(code: Code, tmp_path: Path) -> None:
    raw = doc({"transitions": [], "default": {"kind": "terminate", "reason": "kept"}})
    put(raw, "participants.writer.handoffs", {"to": ["critic"]})
    lines: list[Line] = [{"text": "to nobody", "handoff": "nobody"}, {"text": "mine"}]
    run = scripted(raw, {"writer": lines})
    events = await code.run(run, tmp_path / "out", {"text": "bees"})
    assert turns(events) == [("writer", "mine")]
    told = str(run.llms["writer"].calls[1][-1]["content"])
    assert "critic" in told
    assert "nobody" not in told.replace("'nobody' is not one of", "")


@on_a_jumping_clock
async def test_a_deadline_ag2_loses_still_ends_its_conversation(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    run = scripted(losing_its_deadline(monkeypatch), {"writer": ["v1"]})
    events = await Code("ag2").run(run, tmp_path / "out", {"text": "bees"})
    said = [(e["event"], e.get("reason")) for e in events]
    assert said == [("end", "timeout"), ("done", "timeout")]
