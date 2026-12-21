# SPDX-License-Identifier: Apache-2.0
"""wactorz's fake provider answers as a flow asks: offered tools, a pick, a structured reply."""

import json
from pathlib import Path

import pytest
from wactorz.agents.llm.providers.fake import DEFAULT_REPLY, FakeProvider
from wactorz.llm_factory import ProviderUnavailableError

import waldiez
from tests.conftest import put, read
from tests.test_agent import REVIEW, built, call
from tests.test_cli_run import written
from tests.test_native import Recording
from waldiez import local
from waldiez.agent.scripted import answering_tools, scripted
from waldiez.engine.native import PICK_CANDIDATES, PICK_ONE, REPLY_AS_JSON
from waldiez.local import prepare


def offering(folder: Path) -> Path:
    """The review flow in ``folder``, its writer offered a tool and its critic a handoff."""
    raw = read(REVIEW)
    put(raw, "tools", {"count": {"kind": "module", "ref": "tools:count"}})
    put(raw, "participants.writer.tools", ["count"])
    put(raw, "participants.critic.handoffs", {"to": ["writer"]})
    _ = (folder / "tools.py").write_text("def count(t: str) -> int:\n    return 1\n", "utf-8")
    flow = folder / "review.waldiez"
    _ = flow.write_text(json.dumps(raw), "utf-8")
    return flow


async def test_a_run_here_answers_turns_offered_tools(tmp_path: Path) -> None:
    outcome = await waldiez.run(offering(tmp_path), "hi", llm="fake", show=False)
    assert outcome.failure is None
    assert outcome.output == {"id": None, "text": DEFAULT_REPLY}


async def test_an_agent_s_run_does_too(tmp_path: Path) -> None:
    agent = built(waldiez.build(offering(tmp_path)))
    assert await call(agent, {"id": "d-7", "text": "a draft"}) == {"id": "d-7", "text": "v2"}


def test_any_other_provider_is_left_as_it_is() -> None:
    other = Recording(["hi"])
    assert answering_tools(other) is other
    assert answering_tools(None) is None


async def told(system: str, said: int = 1, script: dict[str, str] | None = None) -> str:
    """What the fake, as a flow's run asks it, says to ``system`` after ``said`` messages."""
    fake = scripted(FakeProvider(script=script))
    text, _usage = await fake.complete([{"role": "user", "content": "x"}] * said, system)
    return text


def as_json(schema: object) -> str:
    return f"Be brief.\n\n{REPLY_AS_JSON}\n{json.dumps(schema)}"


async def test_a_pick_is_each_candidate_in_turn() -> None:
    listed = f"{PICK_CANDIDATES}- writer: writes\n- critic: reads: and judges{PICK_ONE}"
    assert [await told(listed, n) for n in (1, 2, 3)] == ["critic", "writer", "critic"]
    assert await told(f"{PICK_CANDIDATES}{PICK_ONE}") == DEFAULT_REPLY


@pytest.mark.parametrize(
    ("schema", "made"),
    [
        (
            {
                "type": "object",
                "required": ["to", "n", "ok"],
                "properties": {
                    "to": {"enum": ["a", "b"]},
                    "n": {"type": "integer", "minimum": 2.5},
                    "ok": {"type": "boolean"},
                    "spare": {"type": "string"},
                },
            },
            {"to": "a", "n": 3, "ok": False},
        ),
        ({"properties": {}, "required": ["x"]}, {"x": DEFAULT_REPLY}),
        ({"type": "array", "minItems": 2, "items": {"const": 1}}, [1, 1]),
        ({"type": "array"}, []),
        ({"type": ["null", "number"], "exclusiveMinimum": 4}, 5),
        ({"type": "number", "minimum": -3}, 0),
        ({"type": "null"}, None),
        ({"type": "string", "maxLength": 4}, DEFAULT_REPLY[:4]),
        ({"type": "string", "minLength": 80}, DEFAULT_REPLY.ljust(80, ".")),
        ({"anyOf": [{"type": "boolean"}, {"type": "string"}]}, False),
        ({"$defs": {"a~/b": {"type": "integer"}}, "$ref": "#/$defs/a~0~1b"}, 0),
    ],
)
async def test_a_structured_reply_is_the_simplest_its_schema_takes(
    schema: object, made: object
) -> None:
    assert json.loads(await told(as_json(schema))) == made


@pytest.mark.parametrize(
    "schema",
    [
        {"type": "string", "pattern": "^[0-9]+$"},  # made, and it does not match
        {"$ref": "https://example.com/s.json"},
        {"$ref": "#/$defs/missing"},
        {"$defs": {"loop": {"$ref": "#/$defs/loop"}}, "$ref": "#/$defs/loop"},
        {"properties": {"x": True}, "required": ["x"]},
    ],
)
async def test_a_schema_with_no_simplest_object_is_answered_as_ever(schema: object) -> None:
    assert await told(as_json(schema)) == DEFAULT_REPLY


async def test_what_its_script_says_is_kept_when_the_flow_takes_it() -> None:
    listed = f"{PICK_CANDIDATES}- writer: writes\n- critic: reads{PICK_ONE}"
    assert await told(listed, 2, {"": " critic "}) == "critic"
    assert await told(listed, 2, {"": "nobody"}) == "writer"  # not a candidate: in turn
    schema = {"type": "object", "required": ["n"], "properties": {"n": {"type": "integer"}}}
    assert await told(as_json(schema), script={"": '{"n": 7}'}) == '{"n": 7}'
    assert json.loads(await told(as_json(schema), script={"": '{"n": "7"}'})) == {"n": 0}
    assert json.loads(await told(as_json(schema), script={"": "seven"})) == {"n": 0}


async def test_a_schema_that_is_not_an_object_is_answered_as_ever() -> None:
    assert await told(f"{REPLY_AS_JSON}\n[1]") == DEFAULT_REPLY
    assert await told(f"{REPLY_AS_JSON}\nnot json") == DEFAULT_REPLY


def test_on_the_fake_every_model_is_the_fake(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    raw = read(REVIEW)
    put(raw, "models.other", {"provider": "openai", "model": "big"})
    put(raw, "participants.critic.model", "other")

    def refused(provider: str, _model: str) -> object:
        raise ProviderUnavailableError.unknown(provider)

    monkeypatch.setattr(local, "agent_provider", refused)  # never asked
    prepared = prepare(written(tmp_path, raw), llm=" Fake ")
    assert prepared.models["other"] is prepared.system
    assert prepared.calls == ["fake"]
    for name in ("writer", "critic"):
        put(raw, f"participants.{name}.model", "other")
    alone = prepare(written(tmp_path, raw), llm="fake")
    assert (alone.system, isinstance(alone.models["other"], FakeProvider)) == (None, True)
