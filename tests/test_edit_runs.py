# SPDX-License-Identifier: Apache-2.0
"""`waldiez edit`'s runs: the page's document run here over a WebSocket, people answered there."""

import asyncio
import contextlib
import json
import threading
from collections.abc import AsyncGenerator, AsyncIterator
from dataclasses import dataclass, field
from http import HTTPStatus
from pathlib import Path
from typing import TYPE_CHECKING, cast

import pytest
from aiohttp import ClientWebSocketResponse, WSServerHandshakeError, web
from aiohttp.test_utils import TestClient, TestServer
from wactorz.client import ClientError

from tests.conftest import put, read
from tests.test_agent import REVIEW
from waldiez.edit import Editing, Folder
from waldiez.edit.runs import Session, given_input
from waldiez.edit.server import make_app
from waldiez.engine.debug import Action
from waldiez.engine.native import Question
from waldiez.follow import FollowError, Following
from waldiez.launch import Launch, Launched
from waldiez.tools import resolve

if TYPE_CHECKING:
    from pydantic import JsonValue

    from waldiez.engine.tools import Toolset
    from waldiez.flow.model import Flow, JsonObject

TOKEN = "t"  # noqa: S105  # a test's own token
#: The writer's draft for every start, and the critic's approval of it (as `test_cli_run`).
SCRIPT = {"draft:": "Clean draft, done.", "Clean draft, done.": "APPROVED"}

NOT_A_RUN = "a run is a flow document, its input as text, here or wactorz, and whether to step it"

Client = TestClient[web.Request, web.Application]
Message = dict[str, "JsonValue"]


@pytest.fixture(autouse=True)
def fake_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_FAKE_SCRIPT", json.dumps(SCRIPT))


@pytest.fixture
async def client(tmp_path: Path) -> AsyncIterator[Client]:
    editing = Editing(Folder(tmp_path), None, TOKEN, {}, launch=Launch({}, llm="fake"))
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


async def test_its_tools_are_imported_off_the_servers_loop(
    client: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    here: list[bool] = []

    def importing(flow: "Flow", *, folder: Path) -> dict[str, "Toolset"]:
        here.append(threading.current_thread() is threading.main_thread())
        return resolve(flow, folder=folder)

    monkeypatch.setattr("waldiez.local.resolve", importing)
    ws = await socket(client)
    await ws.send_json({"type": "run", "doc": read(REVIEW), "input": "hi"})
    _ = await until(ws, "event", "done")
    _ = await ws.close()
    assert here == [False]


async def test_a_flow_as_large_as_may_be_saved_may_be_run(client: Client) -> None:
    ws = await socket(client)
    raw = read(REVIEW)
    raw["ui"] = {"x-note": "x" * 5_000_000}  # past what aiohttp takes by itself
    await ws.send_json({"type": "run", "doc": raw, "input": "hi"})
    assert events(await until(ws, "event", "done"))[-1]["outcome"] == "success"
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


async def test_a_stepped_run_is_held_at_its_stops_until_the_page_says(client: Client) -> None:
    ws = await socket(client)
    await ws.send_json({"type": "run", "doc": read(REVIEW), "input": "hi", "step": True})
    told = events(await until(ws, "event", "paused"))
    assert told[-1]["stop"] == {
        "kind": "start",
        "conversation": "review",
        "depth": 0,
        "turn": 0,
        "speaker": "writer",
        "why": "start",
        "transition": None,
    }
    assert "history" not in json.dumps(told[-1])
    await ws.send_json({"type": "step"})
    told += events(await until(ws, "event", "paused"))
    assert cast("JsonObject", told[-1]["stop"])["kind"] == "turn"
    await ws.send_json({"type": "go"})
    told += events(await until(ws, "event", "done"))
    assert [e["event"] for e in told] == [
        *["paused", "paused", "speaking", "turn", "speaking", "turn", "end", "done"]
    ]
    assert [e["seq"] for e in told] == [1, 2, 3, 4, 5, 6, 7, 8]
    assert len({str(e["run"]) for e in told}) == 1
    # Over: what it is told now goes nowhere, and the next run is not held.
    await ws.send_json({"type": "step"})
    await ws.send_json({"type": "run", "doc": read(REVIEW), "input": "hi"})
    heard = await until(ws, "event", "done")
    assert all(m["type"] == "event" for m in heard)
    assert "paused" not in [e["event"] for e in events(heard)]
    _ = await ws.close()


async def test_a_stepped_run_that_goes_on_is_held_again_when_told_to_pause(client: Client) -> None:
    ws = await socket(client)
    doc = with_editor(options=["APPROVED"])
    await ws.send_json({"type": "run", "doc": doc, "input": "hi", "step": True})
    _ = await until(ws, "event", "paused")
    await ws.send_json({"type": "go"})
    asked = (await until(ws, "question"))[-1]
    await ws.send_json({"type": "pause"})
    await ws.send_json({"type": "answer", "id": asked["id"], "answer": "APPROVED"})
    held = events(await until(ws, "event", "paused"))[-1]
    assert cast("JsonObject", held["stop"])["kind"] == "transition"
    await ws.send_json({"type": "stop"})
    done = events(await until(ws, "event", "done"))[-1]
    assert (done["seq"], done["outcome"]) == (cast("int", held["seq"]) + 1, "stopped")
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
    wrongs: list[JsonObject] = [{"doc": []}, {"input": 1}, {"where": 1}, {"step": "yes"}]
    for wrong in wrongs:
        await ws.send_json({"type": "run", "doc": read(REVIEW), "input": "", **wrong})
        refused = (await until(ws, "refused"))[-1]
        assert refused["message"] == NOT_A_RUN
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


@pytest.mark.parametrize("asked", ["?token=wrong", ""])
async def test_the_socket_wants_the_token_in_its_address(client: Client, asked: str) -> None:
    with pytest.raises(WSServerHandshakeError) as refused:
        _ = await client.ws_connect(f"/api/run{asked}")
    assert refused.value.status == HTTPStatus.FORBIDDEN


async def test_closing_the_socket_stops_its_run(tmp_path: Path) -> None:
    sent: list[Message] = []
    asked = asyncio.Event()

    async def send(message: "JsonObject") -> None:
        sent.append(message)
        if message["type"] == "question":
            asked.set()

    session = Session(send, tmp_path, Launch({}, llm="fake"))
    await session.take(json.dumps({"type": "run", "doc": with_editor(), "input": "hi"}))
    _ = await asked.wait()
    await session.close()
    assert events(sent)[-1]["outcome"] == "stopped"
    await session.close()  # once stopped, closing again is nothing


async def test_a_page_that_goes_away_mid_run_has_its_run_stopped(
    client: Client, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    stopped = asyncio.Event()
    close = Session.close

    async def closing(self: Session) -> None:
        await close(self)
        stopped.set()

    monkeypatch.setattr(Session, "close", closing)
    ws = await socket(client)
    await ws.send_json({"type": "run", "doc": with_editor(), "input": "hi"})
    _ = await until(ws, "question")
    _ = await ws.close()
    # The server stops the run, and its last words go nowhere.
    async with asyncio.timeout(5):
        _ = await stopped.wait()
    assert [r.message for r in caplog.records if r.levelname == "ERROR"] == []


async def test_a_question_past_its_time_is_no_longer_waited_on(tmp_path: Path) -> None:
    sent: list[Message] = []

    async def send(message: "JsonObject") -> None:
        sent.append(message)

    session = Session(send, tmp_path)
    question = Question("Approve?", ("yes", "no"), "the draft", timeout_s=0.01)
    with pytest.raises(TimeoutError):
        _ = await session.ask(question)
    assert [m["type"] for m in sent] == ["question", "asked"]
    assert sent[0]["timeout_s"] == question.timeout_s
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


# ── on a wactorz started for the run ─────────────────────────────────────────
# `waldiez.launch` and `waldiez.follow` have their own tests (a stand-in wactorz); here the
# run's start and following are stood in for, to see what the page is told.

ON_WACTORZ = "wactorz"


def speaking(seq: int) -> "JsonObject":
    return {"event": "speaking", "run": "w1", "seq": seq, "conversation": "review", "depth": 0}


PAUSED: "JsonObject" = {
    "event": "paused",
    "run": "w1",
    "seq": 2,
    "stop": {"kind": "start", "conversation": "review"},
}


@dataclass
class There:
    """A wactorz run that tells one event, asks a question, and ends with its answer."""

    started: list[tuple["JsonObject", Path | None]] = field(
        default_factory=list[tuple["JsonObject", Path | None]]
    )
    #: Raised by the follow, once its first event is told.
    raises: BaseException | None = None
    #: The run, when it is stepped: held once, until it is told something.
    stepped: "Remote | None" = None
    #: The launch never gets as far as following.
    hangs: bool = False
    #: Set once its wactorz may stop, when it takes a while to.
    stops: asyncio.Event | None = None
    #: Set once a launch has begun.
    launching: asyncio.Event = field(default_factory=asyncio.Event)

    @contextlib.asynccontextmanager
    async def launched(
        self, doc: "JsonObject", _how: Launch, *, origin: Path | None = None
    ) -> AsyncGenerator[Launched]:
        self.started.append((doc, origin))
        self.launching.set()
        if self.hangs:
            await asyncio.sleep(10)
        yield Launched("http://127.0.0.1:1", "draft-review", Path("wactorz.log"))
        if self.stops is not None:
            _ = await self.stops.wait()

    async def follow(self, _running: Launched, given: "JsonObject", how: Following) -> "JsonObject":
        await how.listener(speaking(1))
        if self.raises is not None:
            raise self.raises
        if self.stepped is not None:
            assert how.at_pause is not None
            await how.at_pause(PAUSED, self.stepped)
            _ = await self.stepped.told.get()
        else:
            assert how.at_pause is None
        answer = await how.operator.ask(Question("Approve?", ("yes", "no"), str(given["text"])))
        done: JsonObject = {
            "event": "done",
            "run": "w1",
            "seq": 2,
            "outcome": "success",
            "reason": answer,
        }
        await how.listener(done)
        return done


@pytest.fixture
def there(monkeypatch: pytest.MonkeyPatch) -> There:
    stand_in = There()
    monkeypatch.setattr("waldiez.edit.runs.launched", stand_in.launched)
    monkeypatch.setattr("waldiez.edit.runs.follow", stand_in.follow)
    return stand_in


async def test_a_run_on_wactorz_is_told_as_wactorz_tells_it(
    client: Client, there: There, tmp_path: Path
) -> None:
    ws = await socket(client)
    await ws.send_json({"type": "run", "doc": read(REVIEW), "input": "hi", "where": ON_WACTORZ})
    heard = await until(ws, "question")
    asked = heard[-1]
    assert (asked["text"], asked["context"]) == ("Approve?", "hi")
    await ws.send_json({"type": "answer", "id": asked["id"], "answer": "yes"})
    told = events(heard + await until(ws, "event", "done"))
    assert told == [
        speaking(1),
        {"event": "done", "run": "w1", "seq": 2, "outcome": "success", "reason": "yes"},
    ]
    assert there.started == [(read(REVIEW), tmp_path)]
    _ = await ws.close()


@dataclass
class Remote:
    """A stepped run on the stand-in wactorz, and what it was told."""

    told: asyncio.Queue[str] = field(default_factory=asyncio.Queue[str])
    broken: ClientError | None = None

    async def view(self) -> "JsonValue":
        return {}

    async def tell(self, action: Action, /) -> None:
        if self.broken is not None:
            broken, self.broken = self.broken, None
            raise broken
        self.told.put_nowait(action)


async def test_a_stepped_run_on_wactorz_is_told_what_the_page_says(
    client: Client, there: There
) -> None:
    remote = Remote(broken=ClientError("wactorz is busy"))
    there.stepped = remote
    ws = await socket(client)
    asked: JsonObject = {"type": "run", "doc": read(REVIEW), "input": "hi", "where": ON_WACTORZ}
    await ws.send_json({**asked, "step": True})
    held = events(await until(ws, "event", "paused"))[-1]
    assert held == PAUSED
    await ws.send_json({"type": "step"})
    trouble = (await until(ws, "error"))[-1]
    assert trouble["message"] == "the run was not told: wactorz is busy"
    await ws.send_json({"type": "step"})
    question = (await until(ws, "question"))[-1]
    await ws.send_json({"type": "pause"})
    assert await asyncio.wait_for(remote.told.get(), 5) == "pause"
    await ws.send_json({"type": "answer", "id": question["id"], "answer": "yes"})
    _ = await until(ws, "event", "done")
    _ = await ws.close()


async def test_a_run_on_wactorz_stopped_ends_after_its_last_event(
    client: Client, there: There
) -> None:
    ws = await socket(client)
    await ws.send_json({"type": "run", "doc": read(REVIEW), "input": "hi", "where": ON_WACTORZ})
    _ = await until(ws, "question")
    await ws.send_json({"type": "stop"})
    done = events(await until(ws, "event", "done"))[-1]
    assert (done["run"], done["seq"], done["outcome"]) == ("w1", 2, "stopped")
    there.hangs = True
    there.launching.clear()
    await ws.send_json({"type": "run", "doc": read(REVIEW), "input": "hi", "where": ON_WACTORZ})
    _ = await there.launching.wait()
    await ws.send_json({"type": "stop"})
    done = events(await until(ws, "event", "done"))[-1]
    assert (done["seq"], done["outcome"]) == (1, "stopped")
    assert done["run"] != "w1"
    _ = await ws.close()


async def test_a_run_asked_for_while_the_last_ones_wactorz_stops_waits_for_it(
    client: Client, there: There
) -> None:
    there.stops = asyncio.Event()
    ws = await socket(client)
    asked: JsonObject = {"type": "run", "doc": read(REVIEW), "input": "hi", "where": ON_WACTORZ}
    await ws.send_json(asked)
    question = (await until(ws, "question"))[-1]
    await ws.send_json({"type": "answer", "id": question["id"], "answer": "yes"})
    _ = await until(ws, "event", "done")
    await ws.send_json(asked)  # over, to the page
    await asyncio.sleep(0.05)
    assert len(there.started) == 1
    there.stops.set()
    heard = await until(ws, "question")
    assert [m["type"] for m in heard] == ["event", "question"]
    assert there.started == [there.started[0]] * 2
    _ = await ws.close()


@pytest.mark.parametrize(
    ("raised", "said"),
    [(FollowError.lost(), "FollowError"), (RuntimeError("down"), "RuntimeError: down")],
)
async def test_a_run_on_wactorz_that_breaks_ends_with_why(
    client: Client, there: There, raised: Exception, said: str
) -> None:
    there.raises = raised
    ws = await socket(client)
    await ws.send_json({"type": "run", "doc": read(REVIEW), "input": "hi", "where": ON_WACTORZ})
    done = events(await until(ws, "event", "done"))[-1]
    assert (done["run"], done["seq"], done["outcome"]) == ("w1", 2, "error")
    assert str(done["reason"]).startswith(said)
    _ = await ws.close()


async def test_a_run_wactorz_refuses_is_refused_with_why(client: Client, there: There) -> None:
    there.raises = ClientError("the input does not fit")
    ws = await socket(client)
    await ws.send_json({"type": "run", "doc": read(REVIEW), "input": "hi", "where": ON_WACTORZ})
    refused = (await until(ws, "refused"))[-1]
    assert refused["message"] == "cannot run on wactorz: the input does not fit"
    _ = await ws.close()


async def test_what_cannot_start_on_wactorz_is_refused_with_why(client: Client) -> None:
    ws = await socket(client)
    broken = read(REVIEW)
    put(broken, "participants.writer.model", "missing")
    await ws.send_json({"type": "run", "doc": broken, "input": "", "where": ON_WACTORZ})
    assert (await until(ws, "refused"))[-1]["problems"] != []
    await ws.send_json({"type": "run", "doc": read(REVIEW), "input": "", "where": "moon"})
    assert (await until(ws, "refused"))[-1]["message"] == NOT_A_RUN
    _ = await ws.close()


async def test_a_wactorz_that_cannot_start_is_refused_with_why(tmp_path: Path) -> None:
    # TLS on with no CA: refused before a broker is dialled or anything is started.
    launch = Launch({"MQTT_TLS": "true"}, llm="fake")
    editing = Editing(Folder(tmp_path), None, TOKEN, {}, launch=launch)
    async with TestClient(TestServer(make_app(editing))) as client:
        ws = await socket(client)
        await ws.send_json({"type": "run", "doc": read(REVIEW), "input": "", "where": ON_WACTORZ})
        refused = (await until(ws, "refused"))[-1]
        assert str(refused["message"]).startswith("cannot run on wactorz: MQTT_TLS is on")
        _ = await ws.close()


def test_input_nested_too_deep_is_the_text() -> None:
    deep = '{"text": ' + "[" * 300 + "]" * 300 + "}"
    assert given_input(deep) == {"text": deep}


@pytest.mark.parametrize("where", ["here", ON_WACTORZ])
async def test_a_run_stopped_as_it_is_asked_for_says_its_end(
    tmp_path: Path, there: There, where: str
) -> None:
    there.hangs = True
    sent: list[Message] = []

    async def send(message: "JsonObject") -> None:
        sent.append(message)

    session = Session(send, tmp_path, Launch({}, llm="fake"))
    doc = with_editor()
    await session.take(json.dumps({"type": "run", "doc": doc, "input": "hi", "where": where}))
    await session.take(json.dumps({"type": "stop"}))
    await session.close()
    assert events(sent)[-1]["outcome"] == "stopped"


async def test_a_second_stop_does_not_cut_the_first_ones_closing_short(
    client: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    closing, closed = asyncio.Event(), asyncio.Event()

    async def closes(*_args: object, **_kept: object) -> None:
        try:
            _ = await asyncio.Event().wait()
        finally:
            _ = closing.set()
            await asyncio.sleep(0.05)  # as a server that takes its time to leave
            _ = closed.set()

    monkeypatch.setattr("waldiez.edit.runs.run_local", closes)
    ws = await socket(client)
    await ws.send_json({"type": "run", "doc": read(REVIEW), "input": "hi"})
    await asyncio.sleep(0.05)
    await ws.send_json({"type": "stop"})
    _ = await asyncio.wait_for(closing.wait(), 5)
    await ws.send_json({"type": "stop"})
    told = events(await until(ws, "event", "done"))
    assert told[-1]["outcome"] == "stopped"
    assert closed.is_set()
    _ = await ws.close()
