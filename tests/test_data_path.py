# SPDX-License-Identifier: Apache-2.0
"""What the flow runner refuses, and what an export still takes."""

import importlib
from typing import cast, get_args

import pytest
from packaging.requirements import Requirement
from pydantic import JsonValue

import waldiez
from tests.conftest import append, messages, put
from tests.test_engine import conv, flow_of
from waldiez.flow import DataPathPolicy, FlowError
from waldiez.flow.data_path import (
    WACTORZ_OWN_ACTORS,
    Installed,
    installed,
    nesting,
    worst_turns,
)
from waldiez.flow.model import JsonObject, ProviderName


def data_problems(
    flow: JsonObject, policy: DataPathPolicy | None = None, is_installed: Installed = installed
) -> list[str]:
    _ = waldiez.load(flow)  # always fine for an export
    try:
        loaded = waldiez.load(flow, path="data", policy=policy, is_installed=is_installed)
    except FlowError as error:
        return messages(error)
    return [f"warning {w}" for w in loaded.warnings]


def test_mcp_by_command_or_url_is_export_only(review: JsonObject) -> None:
    put(
        review,
        "tools",
        {
            "kb": {"kind": "mcp", "command": ["kb-server", "--stdio"], "env": ["KB_TOKEN"]},
            "web": {"kind": "mcp", "url": "http://localhost:9000/mcp"},
            "named": {"kind": "mcp", "server": "kb"},
            "fn": {"kind": "registered", "name": "fn"},
        },
    )
    put(review, "participants.writer.tools", ["kb", "web", "named", "fn"])
    found = data_problems(review)
    assert [f.split(":")[0] for f in found] == ["/tools/kb/command", "/tools/web/url"]
    assert found[0].startswith("/tools/kb/command: an MCP server started by command is a program")
    assert "reaches only servers the deployment names" in found[1]


def with_actor(flow: JsonObject, actor: str) -> None:
    put(flow, "participants.helper", {"kind": "agent", "name": "helper", "actor": actor})
    append(flow, "conversations.review.participants", "helper")


@pytest.mark.parametrize("actor", sorted(WACTORZ_OWN_ACTORS))
def test_wactorz_own_actors_are_never_reached(review: JsonObject, actor: str) -> None:
    with_actor(review, actor)
    assert data_problems(review) == [
        f"/participants/helper/actor: {actor!r} is one of wactorz's own actors"
    ]


def test_no_actor_is_allowed_unless_the_deployment_says(review: JsonObject) -> None:
    with_actor(review, "uptime")
    refused = [
        (
            "/participants/helper/actor: 'uptime' is not in this flow runner's allowlist"
            " (the deployment sets which actors a flow may ask)"
        )
    ]
    assert data_problems(review) == refused
    assert data_problems(review, DataPathPolicy(actor_allowlist=frozenset({"weather"}))) == refused
    assert data_problems(review, DataPathPolicy(actor_allowlist=frozenset({"uptime"}))) == []
    assert data_problems(review, DataPathPolicy(actor_allowlist=None)) == []


def not_allowed(mid: str, provider: str, model: str) -> str:
    return (
        f"/models/{mid}: {provider} model {model!r} is not in this flow runner's model"
        " allowlist (the deployment sets which models other than the system's a flow may call)"
    )


def test_no_other_model_is_called_unless_the_deployment_says(review: JsonObject) -> None:
    put(review, "models.spare", {"provider": "openai", "model": "gpt-5"})  # never called
    assert data_problems(review) == []
    put(review, "models.local", {"provider": "ollama", "model": "qwen2.5:7b"})
    put(review, "participants.critic.model", "local")
    refused = [not_allowed("local", "ollama", "qwen2.5:7b")]
    assert data_problems(review) == refused
    assert data_problems(review, DataPathPolicy(model_allowlist=frozenset({"openai"}))) == refused
    assert data_problems(review, DataPathPolicy(model_allowlist=frozenset({"ollama:qwen3"}))) == (
        refused
    )
    for allowed in ("ollama", "ollama:qwen2.5:7b"):
        assert data_problems(review, DataPathPolicy(model_allowlist=frozenset({allowed}))) == []
    assert data_problems(review, DataPathPolicy(model_allowlist=None)) == []


def test_a_default_of_another_provider_is_refused_once(review: JsonObject) -> None:
    put(review, "models.default", {"provider": "anthropic", "model": "claude-haiku-5-5"})
    assert data_problems(review) == [not_allowed("default", "anthropic", "claude-haiku-5-5")]


def test_packages_are_checked_never_installed(review: JsonObject) -> None:
    put(
        review,
        "agent.requires",
        {"packages": ["pydantic>=2", "surely-not-installed-pkg"]},
    )
    assert data_problems(review) == [
        (
            "/agent/requires/packages/1: 'surely-not-installed-pkg' is not installed;"
            " the flow runner never installs packages"
        ),
    ]
    put(review, "agent.requires", {"packages": ["anything"]})
    assert data_problems(review, is_installed=lambda _r: True) == []


def test_installed_reads_versions() -> None:
    assert installed(Requirement("pydantic>=2"))
    assert installed(Requirement("pydantic"))
    assert not installed(Requirement("pydantic<1"))
    assert not installed(Requirement("surely-not-installed-pkg"))


def test_own_actors_match_wactorz() -> None:
    # Internal in wactorz, so mirrored; this keeps the copy honest.
    lifecycle = importlib.import_module("wactorz.agents.main.lifecycle")
    protected: object = getattr(lifecycle, "PROTECTED_AGENTS", None)
    assert protected == WACTORZ_OWN_ACTORS


def test_every_provider_is_one_wactorz_builds() -> None:
    # `_PROVIDERS` is internal in wactorz; this keeps the format's list honest.
    factory = importlib.import_module("wactorz.llm_factory")
    builders: object = getattr(factory, "_PROVIDERS", None)
    assert isinstance(builders, dict)
    named = set(get_args(ProviderName)) - {"system"}
    assert named <= set(cast("dict[str, object]", builders))


def test_a_regex_in_any_schema_is_export_only(review: JsonObject) -> None:
    put(
        review,
        "agent.input_schema",
        {
            "type": "object",
            "properties": {
                "text": {"type": "string"},
                "id": {"type": "integer"},
                "code": {"type": "string", "pattern": "^(a+)+$"},
                "pattern": {"type": "string"},  # a field named so, not the keyword
                "a/b": {"allOf": [{"type": "string"}, {"pattern": "x"}]},
            },
            "const": {"pattern": "data, never matched"},
        },
    )
    put(review, "agent.output_schema", {"x-extra": {"pattern": "y"}})
    put(
        review,
        "participants.critic.response_schema",
        {"type": "object", "patternProperties": {"^v": {"type": "string"}}},
    )
    refused = (
        ": a regex can take time without bound to match: export only, refused by the flow runner"
    )
    assert data_problems(review) == [
        f"/agent/input_schema/properties/code/pattern{refused}",
        f"/agent/input_schema/properties/a~1b/allOf/1/pattern{refused}",
        f"/agent/output_schema/x-extra/pattern{refused}",
        f"/participants/critic/response_schema/patternProperties{refused}",
    ]


# ── what a run may use up ─────────────────────────────────────────────────────


def chain(levels: int, turns: int = 2, **agent: JsonValue) -> JsonObject:
    """Conversations c0 → c1 → … each starting the next after every turn."""
    conversations: JsonObject = {}
    for i in range(levels + 1):
        routing: JsonValue = (
            {"default": {"kind": "conversation", "conversation": f"c{i + 1}"}} if i < levels else {}
        )
        conversations[f"c{i}"] = conv([f"p{i}"], routing, max_turns=turns)
    return flow_of(conversations, **agent)


def test_a_runs_worst_case_counts_every_sub_conversation_at_every_cap() -> None:
    flow = waldiez.load(chain(4)).flow
    assert nesting(flow) == {"c0": 4, "c1": 3, "c2": 2, "c3": 1, "c4": 0}
    assert worst_turns(flow) == {"c0": 62, "c1": 30, "c2": 14, "c3": 6, "c4": 2}


def test_the_deployment_caps_what_a_data_path_run_uses_up() -> None:
    assert data_problems(chain(3)) == []  # within every default
    deep = chain(4)
    assert data_problems(deep) == [
        (
            "/agent/entry: sub-conversations nest 4 deep below 'c0',"
            " more than the 3 this flow runner allows"
        ),
    ]
    assert data_problems(deep, DataPathPolicy(max_depth=4)) == []
    assert data_problems(chain(3), DataPathPolicy(max_run_turns=20)) == [
        (
            "/agent: a run can take 30 turns with its sub-conversations,"
            " more than the 20 this flow runner allows"
        ),
    ]
    then = flow_of({"c0": conv(["p0"], max_turns=12), "c1": conv(["p1"], max_turns=12)})
    put(then, "agent.then", ["c1"])
    assert data_problems(then, DataPathPolicy(max_run_turns=24)) == []
    assert data_problems(then, DataPathPolicy(max_run_turns=23)) == [
        (
            "/agent: a run can take 24 turns with its sub-conversations,"
            " more than the 23 this flow runner allows"
        ),
    ]
    assert data_problems(chain(0, turns=30)) == [
        "/conversations/c0/max_turns: 30 turns, more than the 25 this flow runner allows",
    ]
    assert data_problems(chain(0, concurrency=5)) == [
        "/agent/concurrency: 5 runs at once, more than the 4 this flow runner allows",
    ]


def test_a_flows_own_run_cap_is_judged_in_place_of_its_worst_case() -> None:
    capped = chain(3)
    put(capped, "agent.max_run_turns", 20)
    assert data_problems(capped, DataPathPolicy(max_run_turns=20)) == []
    put(capped, "agent.max_run_turns", 21)
    assert data_problems(capped, DataPathPolicy(max_run_turns=20)) == [
        "/agent/max_run_turns: 21 turns a run, more than the 20 this flow runner allows",
    ]


def test_each_conversation_of_the_sequence_is_judged_where_it_is_named() -> None:
    flow = chain(4)
    put(flow, "agent.entry", "c4")
    put(flow, "agent.then", ["c0"])
    found = data_problems(flow, DataPathPolicy(max_run_turns=1000))
    assert [f.split(":")[0] for f in found] == ["/agent/then/0"]


def test_a_wrong_or_circular_conversation_is_said_as_for_an_export(review: JsonObject) -> None:
    put(review, "conversations.review.max_turns", 1000)
    call: JsonObject = {"kind": "conversation", "conversation": "nope"}
    put(review, "conversations.review.routing.default", call)
    put(review, "agent.then", ["gone"])
    with pytest.raises(FlowError) as caught:
        _ = waldiez.load(review, path="data")
    found = "\n".join(messages(caught.value))
    assert "no conversation 'nope'" in found
    assert "no conversation 'gone'" in found
    assert "1000 turns, more than the" in found
    put(review, "agent.then", [])
    call["conversation"] = "review"
    put(review, "conversations.review.routing.default", call)
    with pytest.raises(FlowError, match=r"cycle|itself"):
        _ = waldiez.load(review, path="data")
