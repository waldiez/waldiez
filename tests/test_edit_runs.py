# SPDX-License-Identifier: Apache-2.0
"""`waldiez edit`'s runs: the page's document run here over a WebSocket, people answered there."""

import asyncio
import json
from collections.abc import AsyncIterator
from http import HTTPStatus
from pathlib import Path
from typing import TYPE_CHECKING, cast

import pytest
from aiohttp import ClientWebSocketResponse, WSServerHandshakeError, web
from aiohttp.test_utils import TestClient, TestServer

from tests.conftest import put, read
from tests.test_agent import REVIEW
from waldiez.edit import Editing, Folder
from waldiez.edit.runs import Session, given_input
from waldiez.edit.server import make_app
from waldiez.engine.native import Question

if TYPE_CHECKING:
    from pydantic import JsonValue

    from waldiez.flow.model import JsonObject

TOKEN = "t"  # noqa: S105  # a test's own token
#: The writer's draft for every start, and the critic's approval of it (as `test_cli_run`).
SCRIPT = {"draft:": "Clean draft, done.", "Clean draft, done.": "APPROVED"}

Client = TestClient[web.Request, web.Application]
Message = dict[str, "JsonValue"]


@pytest.fixture(autouse=True)
def fake_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_FAKE_SCRIPT", json.dumps(SCRIPT))


@pytest.fixture
async def client(tmp_path: Path) -> AsyncIterator[Client]:
    editing = Editing(Folder(tmp_path), None, TOKEN, {}, llm="fake")
    async with TestClient(TestServer(make_app(editing))) as c:
        yield c


async def socket(client: Client) -> ClientWebSocketResponse:
    return await client.ws_connect(f"/api/run?token={TOKEN}")


async def until(ws: ClientWebSocketResponse, kind: str, event: str | None = None) -> list[Message]:
    """Every message up to and including the first of ``kind`` (and ``event``, for events)."""
    heard: list[Message] = []
    while True:
        message = cast("Message", await asyncio.wait_for(ws.receive_json(), 5))
        heard.append(message)
        inner = message.get("event")
        if message["type"] == kind and (
            event is None or (isinstance(inner, dict) and inner.get("event") == event)
        ):
            return heard


def events(heard: list[Message]) -> list["JsonObject"]:
    return [cast("JsonObject", m["event"]) for m in heard if m["type"] == "event"]


def with_editor(**editor: "JsonValue") -> "JsonObject":
    """The review flow with a person, the editor, in the critic's place."""
    raw = read(REVIEW)
    put(raw, "participants.editor", {"kind": "human", "name": "editor", **editor})
    put(raw, "conversations.review.participants", ["writer", "editor"])
    put(raw, "conversations.review.routing.transitions.0.when.of.0.participant", "editor")
    return raw


async def test_the_documents_run_is_told_event_by_event_with_its_run_and_number(
    client: Client,
) -> None:
    ws = await socket(client)
    await ws.send_json({"type": "run", "doc": read(REVIEW), "input": "hi"})
    told = events(await until(ws, "event", "done"))
    assert [e["event"] for e in told] == ["speaking", "turn", "speaking", "turn", "end", "done"]
    assert [e["seq"] for e in told] == [1, 2, 3, 4, 5, 6]
    assert len({str(e["run"]) for e in told}) == 1
    assert told[-1]["outcome"] == "success"
    _ = await ws.close()


async def test_a_person_is_asked_on_the_page_and_answers_there(client: Client) -> None:
    ws = await socket(client)
    await ws.send_json(
        {"type": "run", "doc": with_editor(options=["APPROVED", "revise"]), "input": "hi"}
    )
    asked = (await until(ws, "question"))[-1]
    assert (asked["text"], asked["options"]) == ("Your turn as editor.", ["APPROVED", "revise"])
    await ws.send_json({"type": "answer", "id": asked["id"], "answer": "APPROVED"})
    heard = await until(ws, "event", "done")
    assert {"type": "asked", "id": asked["id"]} in heard
    assert events(heard)[-1]["outcome"] == "success"
    _ = await ws.close()


async def test_stop_stops_the_run_and_says_so(client: Client) -> None:
    ws = await socket(client)
    await ws.send_json({"type": "run", "doc": with_editor(), "input": "hi"})
    asked = (await until(ws, "question"))[-1]
    assert asked["options"] == []
    await ws.send_json({"type": "run", "doc": read(REVIEW), "input": ""})
    refused = (await until(ws, "refused"))[-1]
    assert refused["message"] == "a run is going on this page: stop it first"
    await ws.send_json({"type": "answer", "id": "someone else's", "answer": "x"})
    await ws.send_json({"type": "stop"})
    done = events(await until(ws, "event", "done"))[-1]
    assert (done["outcome"], done["reason"]) == ("stopped", "stopped")
    _ = await ws.close()


async def test_what_cannot_run_is_refused_with_why(client: Client) -> None:
    ws = await socket(client)
    broken = read(REVIEW)
    put(broken, "participants.writer.model", "missing")
    await ws.send_json({"type": "run", "doc": broken, "input": ""})
    refused = (await until(ws, "refused"))[-1]
    assert refused["problems"] != []
    await ws.send_json({"type": "run", "doc": read(REVIEW.parent / "support.waldiez"), "input": ""})
    refused = (await until(ws, "refused"))[-1]
    assert "an agent participant asks another wactorz actor" in str(refused["message"])
    await ws.send_json({"type": "run", "doc": [], "input": ""})
    refused = (await until(ws, "refused"))[-1]
    assert refused["message"] == "a run is a flow document and its input as text"
    await ws.send_json({"type": "run", "doc": read(REVIEW), "input": '{"id": "d1"}'})
    refused = (await until(ws, "refused"))[-1]
    assert str(refused["message"]).startswith("the input does not fit the flow:")
    _ = await ws.close()


async def test_a_run_that_breaks_is_said_as_its_done_event(
    client: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def broken(*_args: object, **_kwargs: object) -> object:
        down = "the model is down"
        raise RuntimeError(down)

    monkeypatch.setattr("waldiez.edit.runs.run_local", broken)
    ws = await socket(client)
    await ws.send_json({"type": "run", "doc": read(REVIEW), "input": "hi"})
    done = events(await until(ws, "event", "done"))[-1]
    assert (done["outcome"], done["reason"]) == ("error", "RuntimeError: the model is down")
    _ = await ws.close()


async def test_messages_it_cannot_take_are_said(client: Client) -> None:
    ws = await socket(client)
    for sent in ["not json", "[]", '{"no": "type"}']:
        await ws.send_str(sent)
        assert (await until(ws, "error"))[-1]["message"] == "a message is a JSON object with a type"
    await ws.send_json({"type": "dance"})
    assert (await until(ws, "error"))[-1]["message"] == "no message of type 'dance' is taken"
    await ws.send_bytes(b"ignored")
    _ = await ws.close()


async def test_the_socket_wants_the_token_in_its_address(client: Client) -> None:
    with pytest.raises(WSServerHandshakeError) as refused:
        _ = await client.ws_connect("/api/run?token=wrong")
    assert refused.value.status == HTTPStatus.FORBIDDEN


async def test_closing_the_socket_stops_its_run(tmp_path: Path) -> None:
    sent: list[Message] = []
    asked = asyncio.Event()

    async def send(message: "JsonObject") -> None:
        sent.append(message)
        if message["type"] == "question":
            asked.set()

    session = Session(send, tmp_path, llm="fake")
    await session.take(json.dumps({"type": "run", "doc": with_editor(), "input": "hi"}))
    _ = await asked.wait()
    await session.close()
    assert events(sent)[-1]["outcome"] == "stopped"
    await session.close()  # once stopped, closing again is nothing


async def test_a_page_that_goes_away_mid_run_is_told_nothing_more(client: Client) -> None:
    ws = await socket(client)
    await ws.send_json({"type": "run", "doc": with_editor(), "input": "hi"})
    _ = await until(ws, "question")
    _ = await ws.close()
    # The server stops the run, and its last words go nowhere.
    await asyncio.sleep(0.05)
    assert ws.closed


async def test_a_question_past_its_time_is_no_longer_waited_on(tmp_path: Path) -> None:
    sent: list[Message] = []

    async def send(message: "JsonObject") -> None:
        sent.append(message)

    session = Session(send, tmp_path)
    with pytest.raises(TimeoutError):
        _ = await session.ask(Question("Approve?", ("yes", "no"), "the draft", timeout_s=0.01))
    assert [m["type"] for m in sent] == ["question", "asked"]
    assert session.waiting == {}


@pytest.mark.parametrize(
    ("text", "given"),
    [
        ("", {}),
        ("  ", {}),
        ('{"id": "d1"}', {"id": "d1"}),
        ("hi", {"text": "hi"}),
        ("[1]", {"text": "[1]"}),
    ],
)
def test_the_input_is_an_object_text_or_nothing(text: str, given: "JsonObject") -> None:
    assert given_input(text) == given
