# SPDX-License-Identifier: Apache-2.0
"""What the flow runner refuses, and what an export still takes."""

import importlib

import pytest
from packaging.requirements import Requirement

import waldiez
from tests.conftest import append, messages, put
from waldiez.flow import DataPathPolicy, FlowError
from waldiez.flow.data_path import WACTORZ_OWN_ACTORS, Installed, installed
from waldiez.flow.model import JsonObject


def data_problems(
    flow: JsonObject, policy: DataPathPolicy | None = None, is_installed: Installed = installed
) -> list[str]:
    _ = waldiez.load(flow)  # always fine for an export
    try:
        loaded = waldiez.load(flow, path="data", policy=policy, is_installed=is_installed)
    except FlowError as error:
        return messages(error)
    return [f"warning {w}" for w in loaded.warnings]


def test_mcp_by_command_is_export_only(review: JsonObject) -> None:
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
    assert len(found := data_problems(review)) == 1
    assert found[0].startswith("/tools/kb/command: an MCP server started by command is a program")


def test_models_cannot_send_a_chosen_key_to_a_chosen_host(review: JsonObject) -> None:
    put(
        review,
        "models",
        {
            "default": {"provider": "system"},
            "own": {
                "provider": "anthropic",
                "model": "claude-haiku-5-5",
                "api_key_env": "ANTHROPIC_API_KEY",
            },
            "gem": {"provider": "gemini", "model": "gemini-3", "api_key_env": "GOOGLE_API_KEY"},
            "other": {
                "provider": "openai",
                "model": "gpt-5",
                "api_key_env": "AWS_SECRET_ACCESS_KEY",
            },
            "local": {"provider": "ollama", "model": "llama", "api_key_env": "OPENAI_API_KEY"},
            "host": {
                "provider": "openai_compatible",
                "model": "m",
                "base_url": "https://example.test",
            },
        },
    )
    put(review, "participants.writer.model", "own")
    put(review, "participants.critic.model", "gem")
    put(
        review,
        "conversations.review.routing.default",
        {"kind": "choose", "among": ["writer", "critic"], "by": {"model": "other"}},
    )
    put(review, "conversations.review.result", {"from": "summary", "summary": {"model": "host"}})
    put(review, "x-uses", "local")
    assert data_problems(review) == [
        (
            "/models/other/api_key_env: on the flow runner a openai model reads its provider's"
            " own key (OPENAI_API_KEY), not AWS_SECRET_ACCESS_KEY"
        ),
        (
            "/models/local/api_key_env: on the flow runner a ollama model reads its provider's"
            " own key (none), not OPENAI_API_KEY"
        ),
        "/models/host/base_url: a base_url is refused by the flow runner",
    ]


def test_prices_are_ignored_with_a_warning(review: JsonObject) -> None:
    put(review, "models.default", {"provider": "anthropic", "model": "m", "prices": [0.0, 0.0]})
    assert data_problems(review) == [
        "warning /models/default/prices: ignored by the flow runner: wactorz's own prices apply"
    ]


def with_actor(flow: JsonObject, actor: str) -> None:
    put(flow, "participants.helper", {"kind": "agent", "name": "helper", "actor": actor})
    append(flow, "conversations.review.participants", "helper")


@pytest.mark.parametrize("actor", sorted(WACTORZ_OWN_ACTORS))
def test_wactorz_own_actors_are_never_reached(review: JsonObject, actor: str) -> None:
    with_actor(review, actor)
    assert data_problems(review) == [
        f"/participants/helper/actor: {actor!r} is one of wactorz's own actors"
    ]


def test_an_allowlist_limits_the_actors(review: JsonObject) -> None:
    with_actor(review, "uptime")
    assert data_problems(review) == []
    assert data_problems(review, DataPathPolicy(actor_allowlist=frozenset({"weather"}))) == [
        "/participants/helper/actor: 'uptime' is not in this flow runner's allowlist"
    ]
    assert data_problems(review, DataPathPolicy(actor_allowlist=frozenset({"uptime"}))) == []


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
