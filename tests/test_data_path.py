# SPDX-License-Identifier: Apache-2.0
"""What the flow runner refuses, and what an export still takes."""

import importlib
from typing import cast, get_args

import pytest
from packaging.requirements import Requirement

import waldiez
from tests.conftest import append, messages, put
from waldiez.flow import DataPathPolicy, FlowError
from waldiez.flow.data_path import WACTORZ_OWN_ACTORS, Installed, installed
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


def test_packages_are_checked_never_installed(review: JsonObject) -> None:
    put(
        review,
        "agent.requires",
        {"packages": ["pydantic>=2", "surely-not-installed-pkg", "not a req!"]},
    )
    assert data_problems(review) == [
        (
            "/agent/requires/packages/1: 'surely-not-installed-pkg' is not installed;"
            " the flow runner never installs packages"
        ),
        "/agent/requires/packages/2: 'not a req!' is not a package requirement",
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
