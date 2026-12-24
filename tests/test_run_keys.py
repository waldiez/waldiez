# SPDX-License-Identifier: Apache-2.0
"""A run on keys of its own: sent by its models, on every engine, and never the environment's."""

import asyncio
import importlib
import json
from collections.abc import AsyncGenerator, Awaitable, Callable
from dataclasses import replace
from pathlib import Path
from typing import cast

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer
from wactorz.config import CONFIG
from wactorz.llm_factory import ProviderUnavailableError

from waldiez import run_keys
from waldiez.engine.engines import EngineName
from waldiez.engine.events import Event
from waldiez.flow import FlowError
from waldiez.flow.model import JsonObject
from waldiez.local import LocalRunError, prepare, run_local
from waldiez.run_keys import KEYED, with_keys

OURS = "ours-never-to-be-sent"


def flow(provider: str = "system", model: str | None = None) -> JsonObject:
    """Two turns by one model."""
    used = {"provider": provider}
    if model is not None:
        used["model"] = model
    llm = {"kind": "llm", "prompt": "Answer.", "model": "m"}
    raw = {
        "schema": 1,
        "id": "keyed",
        "name": "Keyed",
        "models": {"m": used, "default": {"provider": "system"}},
        "participants": {"a": {**llm, "name": "A"}, "b": {**llm, "name": "B"}},
        "conversations": {
            "talk": {
                "participants": ["a", "b"],
                "start": {"speaker": "a", "message": "{input.text}"},
                "routing": {"default": {"kind": "round_robin"}},
                "max_turns": 2,
            }
        },
        "agent": {"name": "keyed", "entry": "talk"},
    }
    return cast("JsonObject", json.loads(json.dumps(raw)))


@pytest.fixture(autouse=True)
def ours(monkeypatch: pytest.MonkeyPatch) -> None:
    """This process has keys of its own, for every provider."""
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "OPENAI_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.setenv(name, OURS)


@pytest.fixture
async def sent(monkeypatch: pytest.MonkeyPatch) -> AsyncGenerator[list[str]]:
    """The keys an OpenAI-like server is called with; it answers with the one of each call."""
    keys = list[str]()

    async def answer(request: web.Request) -> web.Response:
        key = request.headers["Authorization"].removeprefix("Bearer ")
        keys.append(key)
        await asyncio.sleep(0.01)  # runs at once are in it together
        said = {"role": "assistant", "content": key}
        return web.json_response(
            {
                "id": "1",
                "object": "chat.completion",
                "created": 0,
                "model": "m",
                "choices": [{"index": 0, "finish_reason": "stop", "message": said}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
            }
        )

    app = web.Application()
    _ = app.router.add_post("/v1/chat/completions", answer)
    async with TestServer(app) as server:
        there = replace(CONFIG, openai_url=str(server.make_url("/v1")), llm_api_key=OURS)
        for module in ("waldiez.run_keys", "waldiez.local", "wactorz.llm_factory"):
            monkeypatch.setattr(importlib.import_module(module), "CONFIG", there)
        yield keys


async def _heard(_event: Event) -> None:
    """The keys are what matters here."""


@pytest.mark.parametrize("engine", ["wactorz", "ag2", "langgraph"])
@pytest.mark.parametrize("named", [True, False])
async def test_runs_at_once_each_send_their_own_key(
    sent: list[str], engine: EngineName, *, named: bool
) -> None:
    raw = flow("openai", "m") if named else flow()

    async def run(key: str) -> object:
        ready = prepare(raw, llm="openai", model="m", engine=engine, keys={"openai": key})
        assert key not in repr(ready)
        return (await run_local(ready, {"text": "hi"}, listener=_heard)).output

    owners = ["key-of-jane", "key-of-john", "key-of-mary"]
    said = await asyncio.gather(*(run(owner) for owner in owners))
    assert all(owner in json.dumps(output) for owner, output in zip(owners, said, strict=True))
    assert sorted(sent) == sorted(owners * 2)


@pytest.mark.parametrize("provider", sorted(KEYED))
def test_each_provider_is_made_with_the_key_given(provider: str) -> None:
    made = with_keys(f" {provider.title()} ", "m", {provider: "theirs"})
    client = cast("object", getattr(made, "client", None))
    if provider == "gemini":
        client = cast("object", vars(client)["_api_client"])
    assert vars(client)["api_key"] == "theirs"
    assert OURS not in str(vars(client).get("auth_token"))


@pytest.mark.parametrize("keys", [{}, {"openai": "theirs"}, {"anthropic": ""}])
def test_a_missing_key_is_not_made_up_for_by_ours(keys: dict[str, str]) -> None:
    said = "This run was given no key for provider 'anthropic'"
    with pytest.raises(LocalRunError, match=said) as system:
        _ = prepare(flow(), llm="anthropic", keys=keys)
    assert "theirs" not in str(system.value)
    with pytest.raises(FlowError, match="cannot be made here") as named:
        _ = prepare(flow("anthropic", "m"), llm="fake-not", keys=keys)
    assert [said in str(each) for each in named.value.problems] == [True]


def test_what_takes_no_key_of_a_run(tmp_path: Path) -> None:
    with pytest.raises(LocalRunError, match="no key can be given for bedrock, opnai: only for"):
        _ = prepare(flow(), llm="fake", keys={"opnai": "x", "bedrock": "y"}, folder=tmp_path)
    with pytest.raises(ProviderUnavailableError, match="this process's own credentials"):
        _ = with_keys("bedrock", "m", {})
    with pytest.raises(ProviderUnavailableError, match="A model is needed"):
        _ = with_keys("openai", " ", {"openai": "theirs"})
    assert prepare(flow(), llm="fake", keys={}).calls == ["fake"]
    assert prepare(flow(), llm="ollama", model="m", keys={}).calls == ["ollama m"]


def test_a_provider_not_installed(monkeypatch: pytest.MonkeyPatch) -> None:
    def missing(_model: str, _key: str) -> object:
        raise ImportError

    monkeypatch.setattr(run_keys, "KEYED", {"nim": ("openai", missing)})
    with pytest.raises(ProviderUnavailableError, match=r"wactorz\[openai\]"):
        _ = with_keys("nim", "m", {"nim": "theirs"})


@pytest.mark.parametrize("provider", sorted(KEYED))
async def test_a_run_closes_its_model_s_connections(
    provider: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready = prepare(flow(), llm=provider, model="m", keys={provider: "theirs"})
    assert ready.system is not None
    client = cast("object", getattr(ready.system, "client", None))
    client = cast("object", getattr(client, "aio", client))
    closed = list[str]()
    name = "aclose" if provider == "gemini" else "close"
    close = cast("Callable[[], Awaitable[None]]", getattr(client, name))

    async def noted() -> None:
        closed.append(provider)
        await close()

    async def answered(*_args: object, **_kwargs: object) -> tuple[str, dict[str, int]]:
        await asyncio.sleep(0)
        return "hi", {}

    monkeypatch.setattr(client, name, noted)
    monkeypatch.setattr(ready.system, "complete", answered)
    assert (await run_local(ready, {"text": "hi"}, listener=_heard)).failure is None
    assert closed == [provider]
