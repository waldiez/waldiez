# SPDX-License-Identifier: Apache-2.0
"""What a flow needs set where it runs: its models' keys and its tools'."""

import functools
from pathlib import Path

import pytest

import waldiez
from tests.conftest import HERE, put
from tests.test_tools import FakeEntryPoint, Registry, problems, with_tools, write
from waldiez import FlowError, Need, env_needs, unmet
from waldiez.flow.model import Flow, JsonObject
from waldiez.tools import needs
from waldiez.tools.needs import declared, tool_needs
from waldiez.tools.servers import Server


@needs("TAVILY_API_KEY", ("GEMINI_API_KEY", "GOOGLE_API_KEY"), "TAVILY_API_KEY")
def search(query: str) -> str:
    return query


def plain(query: str) -> str:
    return query


def with_models(models: JsonObject) -> Flow:
    raw = waldiez.load(HERE / "flows" / "review.waldiez").flow.to_json()
    put(raw, "models", models)
    return waldiez.load(raw).flow


# ── the decorator ─────────────────────────────────────────────────────────────


def test_needs_marks_a_function_and_leaves_it_working() -> None:
    assert search("q") == "q"
    assert declared(search) == (
        ("TAVILY_API_KEY",),
        ("GEMINI_API_KEY", "GOOGLE_API_KEY"),
        ("TAVILY_API_KEY",),
    )
    assert declared(plain) == ()

    @functools.wraps(search)
    def wrapped(query: str) -> str:
        return search(query)

    assert declared(wrapped) == declared(search)


@pytest.mark.parametrize("bad", ["", "has space", "1ST", "A-B", ()])
def test_needs_refuses_what_is_not_a_variable_name(bad: str | tuple[str, ...]) -> None:
    with pytest.raises(ValueError, match="is not an environment variable name"):
        _ = needs(bad)


# ── a flow's tools ────────────────────────────────────────────────────────────


def test_a_registered_tool_needs_what_it_declares_once_each() -> None:
    registry = Registry([FakeEntryPoint("web.search", search), FakeEntryPoint("plain", plain)])
    flow = with_tools(
        {
            "search": {"kind": "registered", "name": "web.search"},
            "plain": {"kind": "registered", "name": "plain"},
        }
    )
    assert tool_needs(flow, entry_points=registry) == [
        Need("/tools/search", ("TAVILY_API_KEY",)),
        Need("/tools/search", ("GEMINI_API_KEY", "GOOGLE_API_KEY")),
    ]
    # nothing is looked up for a flow with no registered tools
    assert tool_needs(with_tools({}), entry_points=registry) == []
    assert registry.asked == 1


def test_a_module_tool_declares_its_needs_as_a_registered_one(tmp_path: Path) -> None:
    folder = write(
        tmp_path,
        {
            "tools.py": (
                "from waldiez.tools import needs\n\n"
                "@needs('ORDERS_TOKEN')\n"
                "def lookup(order: str) -> str:\n    return order\n"
            )
        },
    )
    flow = with_tools({"lookup": {"kind": "module", "ref": "tools:lookup"}})
    assert tool_needs(flow, folder=folder) == [Need("/tools/lookup", ("ORDERS_TOKEN",))]


def test_mcp_servers_need_their_secrets_and_a_command_its_env() -> None:
    named = {
        "kb": Server(url="https://kb/mcp", headers={"Authorization": "env:KB_TOKEN", "X": "1"}),
        "files": Server(command=["serve"], env=["HOME", "HOME"]),
    }
    flow = with_tools(
        {
            "kb": {"kind": "mcp", "server": "kb"},
            "files": {"kind": "mcp", "server": "files"},
            "local": {"kind": "mcp", "command": ["run"], "env": ["DATA_DIR"]},
            "open": {"kind": "mcp", "url": "https://open/mcp"},
        },
        writer=[],
    )
    assert tool_needs(flow, named=named) == [
        Need("/tools/kb/server", ("KB_TOKEN",)),
        Need("/tools/files/server", ("HOME",)),
        Need("/tools/local/env", ("DATA_DIR",)),
    ]


def test_needs_that_cannot_be_told_are_refused_together() -> None:
    def wrong() -> None: ...

    def odd() -> None: ...

    setattr(wrong, "__waldiez_needs__", "TOKEN")  # noqa: B010  # as a hand-written one
    setattr(odd, "__waldiez_needs__", ("A", 1))  # noqa: B010
    registry = Registry(
        [
            FakeEntryPoint("broken", ImportError("nope")),
            FakeEntryPoint("wrong", wrong),
            FakeEntryPoint("odd", odd),
        ]
    )
    flow = with_tools(
        {
            "missing": {"kind": "registered", "name": "not.there"},
            "broken": {"kind": "registered", "name": "broken"},
            "wrong": {"kind": "registered", "name": "wrong"},
            "odd": {"kind": "registered", "name": "odd"},
            "kb": {"kind": "mcp", "server": "kb"},
        },
        writer=[],
    )
    with pytest.raises(FlowError, match="what some of this flow's tools need") as caught:
        _ = tool_needs(flow, entry_points=registry, named={})
    found = problems(caught)
    assert found[0].startswith("/tools/missing/name: no tool 'not.there' is registered")
    assert found[1:4] == [
        "/tools/broken: cannot be loaded: ImportError: nope",
        "/tools/wrong: declares its needs wrong: __waldiez_needs__ is a str, not a tuple",
        (
            "/tools/odd: declares its needs wrong: 1 is not an environment variable name,"
            " or a tuple of them"
        ),
    ]
    assert found[4].startswith("/tools/kb/server: no MCP server 'kb' here")


# ── models, and the whole flow ────────────────────────────────────────────────


def test_models_need_their_providers_keys_and_ollama_and_system_none() -> None:
    flow = with_models(
        {
            "default": {"provider": "system"},
            "fast": {"provider": "anthropic", "model": "claude-haiku-5-5"},
            "local": {"provider": "ollama", "model": "llama3"},
            "wide": {"provider": "gemini", "model": "gemini-3.6-flash"},
        }
    )
    registry = Registry([FakeEntryPoint("web.search", search)])
    raw = flow.to_json()
    put(raw, "tools", {"search": {"kind": "registered", "name": "web.search"}})
    assert [str(n) for n in env_needs(waldiez.load(raw).flow, entry_points=registry)] == [
        "/models/fast/provider: ANTHROPIC_API_KEY or ANTHROPIC_AUTH_TOKEN",
        "/models/wide/provider: GEMINI_API_KEY or GOOGLE_API_KEY",
        "/tools/search: TAVILY_API_KEY",
        "/tools/search: GEMINI_API_KEY or GOOGLE_API_KEY",
    ]


def test_a_need_is_met_by_any_of_its_variables_or_the_systems_key_for_its_provider() -> None:
    key = Need("/models/fast/provider", ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"), "anthropic")
    token = Need("/tools/search", ("TAVILY_API_KEY",))
    assert unmet([key, token], {}) == [key, token]
    assert unmet([key, token], {"ANTHROPIC_AUTH_TOKEN": "t", "TAVILY_API_KEY": ""}) == [token]
    # LLM_API_KEY is the system provider's (anthropic unless LLM_PROVIDER says otherwise)
    assert unmet([key], {"LLM_API_KEY": "k"}) == []
    assert unmet([key], {"LLM_API_KEY": "k", "LLM_PROVIDER": " Anthropic "}) == []
    assert unmet([key], {"LLM_API_KEY": "k", "LLM_PROVIDER": "openai"}) == [key]
    assert unmet([token], {"LLM_API_KEY": "k"}) == [token]


def test_a_server_file_that_cannot_be_read_is_said(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("WALDIEZ_MCP_SERVERS", str(tmp_path / "absent.toml"))
    flow = with_tools({"kb": {"kind": "mcp", "server": "kb"}}, writer=[])
    with pytest.raises(FlowError) as caught:
        _ = tool_needs(flow)
    assert problems(caught)[0].startswith(f"/tools/kb/server: WALDIEZ_MCP_SERVERS={tmp_path}")
