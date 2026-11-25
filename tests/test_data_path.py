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


def test_every_provider_is_one_wactorz_builds() -> None:
    # `_PROVIDERS` is internal in wactorz; this keeps the format's list honest.
    factory = importlib.import_module("wactorz.llm_factory")
    builders: object = getattr(factory, "_PROVIDERS", None)
    assert isinstance(builders, dict)
    named = set(get_args(ProviderName)) - {"system"}
    assert named <= set(cast("dict[str, object]", builders))
