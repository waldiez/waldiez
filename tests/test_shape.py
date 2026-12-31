# SPDX-License-Identifier: Apache-2.0
"""Detection and shape: what the JSON Schema refuses, the models refuse too."""

import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import cast

import pytest
from jsonschema import Draft202012Validator
from jsonschema.protocols import Validator
from pydantic import JsonValue, ValidationError

import waldiez
from tests.conftest import HERE, drop, messages, put, read
from waldiez.flow import Flow, LegacyFlowError, UnsupportedSchemaError, json_schema, loader
from waldiez.flow.errors import FlowError
from waldiez.flow.model import JsonObject
from waldiez.flow.values import MOST_NESTING, TooDeepError, strict_json

LEGACY_07: JsonObject = {
    "type": "flow",
    "version": "0.7.1",
    "id": "wf-1",
    "name": "Old flow",
    "data": {"nodes": [], "edges": [], "agents": {"userProxyAgents": []}},
}

Change = Callable[[JsonObject], None]


def setting(path: str, value: JsonValue) -> Change:
    return lambda flow: put(flow, path, value)


def dropping(path: str) -> Change:
    return lambda flow: drop(flow, path)


#: Changes to review.waldiez that make it invalid in shape.
BAD_SHAPES: dict[str, Change] = {
    "inline api key": setting("models.default.api_key", "sk-123"),
    "code on a tool": setting(
        "tools", {"t": {"kind": "registered", "name": "x", "code": "print()"}}
    ),
    "llm without prompt": dropping("participants.writer.prompt"),
    "summary result without summary": setting("conversations.review.result", {"from": "summary"}),
    "participant result without participant": setting(
        "conversations.review.result", {"from": "participant"}
    ),
    "unknown condition": setting(
        "conversations.review.routing.transitions",
        [{"id": "t", "when": {"kind": "sometimes"}, "then": {"kind": "stay"}}],
    ),
    "choose without by": setting(
        "conversations.review.routing.default", {"kind": "choose", "among": ["writer"]}
    ),
    "dotted writes": setting("participants.writer.writes", "a.b"),
    "unknown top-level key": setting("nodes", []),
    "unknown participant key": setting("participants.writer.temperature", 0.2),
    "bad avatar part": setting("agent.avatar", {"Kind": "monitor"}),
    "avatar value too long": setting("agent.avatar", {"kind": "x" * 40}),
    "zero max_turns": setting("conversations.review.max_turns", 0),
    "agent name with capitals": setting("agent.name", "Draft-Review"),
    "response schema of a string": setting(
        "participants.writer.response_schema", {"type": "string"}
    ),
    "response schema with no type": setting(
        "participants.writer.response_schema", {"properties": {}}
    ),
    "empty model name": setting("models.default", {"provider": "anthropic", "model": ""}),
    "empty registered tool name": setting("tools", {"t": {"kind": "registered", "name": ""}}),
    "empty mcp url": setting("tools", {"t": {"kind": "mcp", "url": ""}}),
    "empty mcp server": setting("tools", {"t": {"kind": "mcp", "server": ""}}),
    "empty mcp command item": setting("tools", {"t": {"kind": "mcp", "command": ["npx", ""]}}),
    "empty topic subscribed": setting("agent.subscribes", ""),
    "empty topic in the list subscribed": setting("agent.subscribes", ["a", ""]),
    "empty topic published": setting("agent.publishes", ""),
    "pip option required by a tool": setting(
        "tools", {"t": {"kind": "module", "ref": "tools:t", "requires": ["--extra-index-url=x"]}}
    ),
    "second line required by a tool": setting(
        "tools",
        {"t": {"kind": "module", "ref": "tools:t", "requires": ["requests\n--index-url x"]}},
    ),
    "pip option among the agent's packages": setting("agent.requires", {"packages": ["-e ."]}),
}

#: An empty name, address or topic, and where the loader says it is.
EMPTY_STRINGS: list[tuple[str, JsonValue, str]] = [
    ("models.default", {"provider": "anthropic", "model": ""}, "/models/default/model"),
    ("tools", {"t": {"kind": "registered", "name": ""}}, "/tools/t/name"),
    ("tools", {"t": {"kind": "mcp", "url": ""}}, "/tools/t/url"),
    ("tools", {"t": {"kind": "mcp", "server": ""}}, "/tools/t/server"),
    ("tools", {"t": {"kind": "mcp", "command": ["npx", ""]}}, "/tools/t/command/1"),
    ("agent.subscribes", "", "/agent/subscribes"),
    ("agent.subscribes", ["a", ""], "/agent/subscribes/1"),
    ("agent.publishes", "", "/agent/publishes"),
]


@pytest.mark.parametrize("change", BAD_SHAPES.values(), ids=BAD_SHAPES.keys())
def test_schema_and_model_both_refuse(review: JsonObject, change: Change) -> None:
    change(review)
    validator = cast("Validator", Draft202012Validator(json_schema()))
    assert list(validator.iter_errors(review)) != [], "schema accepted it"
    with pytest.raises(ValidationError):
        _ = Flow.model_validate(review)
    with pytest.raises(FlowError):
        _ = waldiez.load(review)


def test_a_package_required_is_a_requirement_and_written_as_one(review: JsonObject) -> None:
    put(review, "tools", {"t": {"kind": "module", "ref": "tools:t", "requires": ["requests >= 2"]}})
    put(review, "agent.requires", {"packages": ["pkg[extra] ; python_version > '3.10'"]})
    flow = waldiez.load(review).flow
    tool, requires = flow.tools["t"], flow.agent.requires
    assert getattr(tool, "requires", None) == ["requests>=2"]
    assert requires is not None
    assert requires.packages == ['pkg[extra]; python_version > "3.10"']
    for wrong in ("not a req!", "requests\n", "requests # c"):
        put(review, "agent.requires", {"packages": [wrong]})
        with pytest.raises(FlowError) as caught:
            _ = waldiez.load(review)
        assert [p.pointer for p in caught.value.problems] == ["/agent/requires/packages/0"]
    # What the schema's pattern lets by, the model's own reading refuses.
    with pytest.raises(ValidationError, match="is not a package requirement"):
        _ = Flow.model_validate(
            {**review, "agent": {"name": "a", "requires": {"packages": ["a >"]}}}
        )


def test_extensions_are_kept_everywhere(review: JsonObject) -> None:
    put(review, "x-note", "top")
    put(review, "participants.writer.x-history", {"window": 6})
    put(review, "conversations.review.routing.transitions.0.x-color", "red")
    flow = waldiez.load(review).flow
    assert flow.extensions == {"x-note": "top"}
    assert flow.participants["writer"].extensions == {"x-history": {"window": 6}}
    assert flow.to_json() == review


def test_a_07_file_is_recognised_and_refused() -> None:
    with pytest.raises(LegacyFlowError, match=r"waldiez 0\.7 flow \(written by waldiez 0\.7\.1\)"):
        _ = waldiez.load(LEGACY_07)
    with pytest.raises(LegacyFlowError, match=r"this is a waldiez 0\.7 flow;"):
        _ = waldiez.load({"type": "flow"})
    with pytest.raises(LegacyFlowError, match=r"this is a waldiez 0\.7 flow;"):
        _ = waldiez.load({"data": {}})
    with pytest.raises(FlowError, match=r"not a flow: it has no 'schema'") as caught:
        _ = waldiez.load({})
    assert not isinstance(caught.value, LegacyFlowError)


@pytest.mark.parametrize("schema", [2, 0, "1", True])
def test_an_unknown_schema_version_is_refused(review: JsonObject, schema: JsonValue) -> None:
    review["schema"] = schema
    with pytest.raises(UnsupportedSchemaError):
        _ = waldiez.load(review)


def test_a_file_from_a_windows_editor_is_read_or_said(review: JsonObject, tmp_path: Path) -> None:
    file = tmp_path / "f.waldiez"
    _ = file.write_text(json.dumps(review), "utf-8-sig")
    assert waldiez.load(file).flow.id == review["id"]
    _ = file.write_text(json.dumps(review), "utf-16")
    with pytest.raises(FlowError, match="not text in UTF-8: save it as UTF-8"):
        _ = waldiez.load(file)


@pytest.mark.parametrize("room", [1, 20])
def test_what_nests_too_deep_to_be_checked_is_said(review: JsonObject, room: int) -> None:
    deep: JsonObject = {"type": "object"}
    for _ in range(MOST_NESTING // 2 if room == 1 else 2 * MOST_NESTING):
        deep = {"not": deep}
    put(review, "agent.input_schema", deep)
    usual = sys.getrecursionlimit()
    sys.setrecursionlimit(room * usual)  # with more, pydantic's own limit is the one it meets
    try:
        with pytest.raises(FlowError, match="too much of it is inside something else"):
            _ = waldiez.load(json.dumps(review) if room == 1 else review)
    finally:
        sys.setrecursionlimit(usual)


@pytest.mark.parametrize(
    ("version", "newer"),
    [("99.1", True), ("0.7.1", False), ("tomorrow's", False), (None, False)],
)
def test_a_file_a_newer_waldiez_wrote_says_so_where_it_does_not_fit(
    review: JsonObject, version: str | None, *, newer: bool
) -> None:
    if version is not None:
        review["version"] = version
    review["later"] = 1
    with pytest.raises(FlowError, match="'later' does not match") as caught:
        _ = waldiez.load(review)
    assert ("waldiez 99.1 wrote it" in str(caught.value)) is newer


@pytest.mark.parametrize("tz", ["Europe", "a" * 300])
def test_a_time_zone_the_system_cannot_open_is_none(review: JsonObject, tz: str) -> None:
    put(review, "agent.schedule", {"type": "daily", "at": "09:00", "tz": tz})
    put(review, "agent.schedule_input", {"text": "go"})
    with pytest.raises(FlowError, match="is not a time zone"):
        _ = waldiez.load(review)


def test_not_json_and_not_an_object() -> None:
    with pytest.raises(FlowError, match="not JSON"):
        _ = waldiez.load("{nope")
    with pytest.raises(FlowError, match="a flow is a JSON object"):
        _ = waldiez.load("[1, 2]\n")


def test_errors_point_into_the_tagged_branch(review: JsonObject) -> None:
    put(review, "participants.writer.handoffs", {"to": ["critic"], "sometimes": True})
    with pytest.raises(FlowError) as caught:
        _ = waldiez.load(review)
    found = messages(caught.value)
    assert any(m.startswith("/participants/writer/handoffs:") for m in found)
    assert not any("is not valid under any of" in m for m in found)


def test_a_schedule_is_explained_by_the_branch_its_type_picks(review: JsonObject) -> None:
    put(review, "agent.schedule", {"type": "daily", "at": "nine"})
    with pytest.raises(FlowError) as caught:
        _ = waldiez.load(review)
    assert [m.split(":", 1)[0] for m in messages(caught.value)] == ["/agent/schedule/at"]


@pytest.mark.parametrize(("path", "value", "where"), EMPTY_STRINGS)
def test_an_empty_name_is_said_at_its_field(
    review: JsonObject, path: str, value: JsonValue, where: str
) -> None:
    put(review, path, value)
    with pytest.raises(FlowError) as caught:
        _ = waldiez.load(review)
    assert messages(caught.value) == [f"{where}: '' should be non-empty"]


def test_a_union_without_a_kind_keeps_its_own_error(review: JsonObject) -> None:
    put(review, "participants.writer.prompt", 3)
    with pytest.raises(FlowError) as caught:
        _ = waldiez.load(review)
    assert messages(caught.value) == [
        "/participants/writer/prompt: 3 is not valid under any of the given schemas"
    ]


def test_an_ambiguous_branch_keeps_the_general_error(review: JsonObject) -> None:
    put(review, "participants.writer.kind", "robot")
    with pytest.raises(FlowError) as caught:
        _ = waldiez.load(review)
    assert any("is not valid under any of" in m for m in messages(caught.value))


def test_every_shape_problem_is_reported_at_once(review: JsonObject) -> None:
    put(review, "participants.writer.writes", "a.b")
    put(review, "conversations.review.max_turns", 0)
    with pytest.raises(FlowError) as caught:
        _ = waldiez.load(review)
    pointers = {m.split(":")[0] for m in messages(caught.value)}
    assert {"/participants/writer/writes", "/conversations/review/max_turns"} <= pointers


def test_what_only_the_models_refuse_is_said_where_it_is(
    review: JsonObject, monkeypatch: pytest.MonkeyPatch
) -> None:
    accept_all: Validator = Draft202012Validator({})

    def accepting(_version: int) -> Validator:
        return accept_all

    monkeypatch.setattr(loader, "_validator", accepting)
    put(review, "participants.writer.kind", "robot")
    with pytest.raises(FlowError, match="invalid flow") as caught:
        _ = waldiez.load(review)
    assert any(m.startswith("/participants/writer") for m in messages(caught.value))


def test_flow_error_without_errors_says_its_summary() -> None:
    assert str(FlowError([])) == "invalid flow"


@pytest.mark.parametrize("constant", ["NaN", "Infinity", "-Infinity", "1e999", "-1e999"])
def test_non_json_numbers_are_refused(review: JsonObject, constant: str) -> None:
    text = json.dumps(review).replace('"max_turns": 6', f'"max_turns": {constant}')
    assert constant in text
    with pytest.raises(FlowError, match=f"not JSON: {constant} is not a JSON value"):
        _ = waldiez.load(text)


def test_a_number_is_read_as_it_is_written() -> None:
    assert strict_json("[1.5, -2e3, 9007199254740993]") == [1.5, -2000.0, 9007199254740993]


def test_a_whole_float_is_an_avatar_number_and_a_bool_is_not(review: JsonObject) -> None:
    put(review, "agent.avatar", {"ant": 2.0})
    assert waldiez.load(review).flow.agent.avatar == {"ant": 2}
    put(review, "agent.avatar", {"ant": True})
    with pytest.raises(FlowError):
        _ = waldiez.load(review)


def test_model_params_are_closed(review: JsonObject) -> None:
    put(review, "models.default.params", {"temperature": 0.1, "base_url": "http://x"})
    with pytest.raises(FlowError, match="base_url"):
        _ = waldiez.load(review)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("base_url", "https://example.test"),
        ("api_key_env", "AWS_SECRET_ACCESS_KEY"),
        ("prices", [0.0, 0.0]),
    ],
)
def test_a_model_names_no_key_endpoint_or_price(
    review: JsonObject, field: str, value: JsonValue
) -> None:
    put(review, "models.default", {"provider": "openai", "model": "gpt-5", field: value})
    with pytest.raises(FlowError, match=field):
        _ = waldiez.load(review)


def test_there_is_no_openai_compatible_provider(review: JsonObject) -> None:
    put(review, "models.default", {"provider": "openai_compatible", "model": "m"})
    with pytest.raises(FlowError, match="provider"):
        _ = waldiez.load(review)


def test_json_is_nested_at_most_so_deep_on_every_python() -> None:
    deepest = "[" * MOST_NESTING + "]" * MOST_NESTING
    assert isinstance(strict_json(deepest), list)
    with pytest.raises(TooDeepError, match=f"at most {MOST_NESTING} levels"):
        _ = strict_json(f"[{deepest}]")
    # Brackets in a string nest nothing, escaped quotes and all.
    said = '{"a": "\\"[[[" , "b": "' + "{" * 1000 + '"}'
    assert strict_json(said) == {"a": '"[[[', "b": "{" * 1000}


def test_a_topic_takes_as_many_bytes_as_mqtt_can_say() -> None:
    raw = read(HERE / "flows" / "review.waldiez")
    put(raw, "agent.publishes", "\u00e9" * 32767)
    assert waldiez.load(raw).warnings == []
    put(raw, "agent.publishes", "\u00e9" * 32768)
    with pytest.raises(FlowError) as caught:
        _ = waldiez.load(raw)
    assert messages(caught.value) == ["/agent/publishes: a topic takes at most 65535 bytes"]


def test_a_document_given_as_it_is_holds_no_more_than_a_file_could() -> None:
    raw = read(HERE / "flows" / "review.waldiez")
    put(raw, "agent.output", {"most": float("inf")})
    with pytest.raises(FlowError, match="not JSON"):
        _ = waldiez.load(raw)
