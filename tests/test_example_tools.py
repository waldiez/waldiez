# SPDX-License-Identifier: Apache-2.0
"""The examples' own tools (``examples/<name>/tools.py``), called as their flows call them."""

import asyncio
import datetime as dt
import sys
from collections.abc import AsyncIterator
from types import ModuleType
from typing import cast

import chess
import pytest
from aiohttp import ClientTimeout, web
from aiohttp.test_utils import TestServer
from pydantic import JsonValue

from scripts.notebooks import EXAMPLES
from tests.conftest import obj
from waldiez.engine.tools import ToolError, Toolset
from waldiez.flow import load
from waldiez.tools import resolve
from waldiez.tools.function import FunctionTool


def tools_of(example: str) -> dict[str, Toolset]:
    """An example's tools by id, made as a run of its flow makes them."""
    folder = EXAMPLES / example
    return resolve(load(folder / f"{example}.waldiez").flow, folder=folder)


@pytest.fixture(name="board")
def chess_tools() -> dict[str, Toolset]:
    """The chess flow's tools, by name."""
    return tools_of("chess-game")


async def played(tools: dict[str, Toolset], *moves: str) -> dict[str, JsonValue]:
    """The game after ``moves``, each made on the board the one before left."""
    game: dict[str, JsonValue] = {"board": chess.STARTING_FEN}
    for move in moves:
        args = {"board": game["board"], "move": move}
        game = obj(await tools["make_move"].call("make_move", args))
    return game


async def test_chess_lists_the_legal_moves(board: dict[str, Toolset]) -> None:
    moves = await board["legal_moves"].call("legal_moves", {"board": chess.STARTING_FEN})
    assert isinstance(moves, list)
    assert {"e2e4", "g1f3"} < set(moves)
    assert "e2e5" not in moves


async def test_chess_plays_a_move_and_turns_the_board(board: dict[str, Toolset]) -> None:
    game = await played(board, " `e2e4`.\n")
    assert (game["turn"], game["over"]) == ("black", False)
    assert game["note"] == "white played e4 (e2e4)."
    assert (await played(board, "e2e4", "Nf6"))["note"] == "black played Nf6 (g8f6)."


@pytest.mark.parametrize("move", ["e2e5", "e7e5", "I play e4", "", "0000", "--"])
async def test_chess_leaves_the_board_on_a_move_that_is_not_legal(
    board: dict[str, Toolset], move: str
) -> None:
    game = await played(board, move)
    assert (game["board"], game["turn"], game["over"]) == (chess.STARTING_FEN, "white", False)
    assert "is not a legal move for white" in str(game["note"])


async def test_chess_says_when_the_game_is_over(board: dict[str, Toolset]) -> None:
    game = await played(board, "f2f3", "e7e5", "g2g4", "d8h4")
    assert (game["turn"], game["over"]) == ("white", True)
    assert game["note"] == "black played Qh4# (d8h4). Checkmate: 0-1."


FOUND = {"title": "France", "url": "https://example.org/france", "content": "Mont Blanc"}
KEY = "tvly-test"


@pytest.fixture(name="asked")
async def tavily() -> AsyncIterator[tuple[str, list[JsonValue]]]:
    """A stand-in for Tavily: where it is, and what it was asked by who has the key."""
    asked: list[JsonValue] = []

    async def answer(request: web.Request) -> web.Response:
        if request.headers["Authorization"] != f"Bearer {KEY}":
            return web.json_response({"detail": "Unauthorized"}, status=401)
        asked.append(cast("JsonValue", await request.json()))
        return web.json_response({"query": "q", "results": [{**FOUND, "score": 0.9}]})

    app = web.Application()
    _ = app.router.add_post("/search", answer)
    async with TestServer(app) as server:
        yield str(server.make_url("/search")), asked


def searching(monkeypatch: pytest.MonkeyPatch, url: str, key: str) -> Toolset:
    """The ReAct flow's search, sent to ``url`` with ``key``."""
    search = tools_of("react-search")["web_search"]
    assert isinstance(search, FunctionTool)
    monkeypatch.setattr(sys.modules[search.function.__module__], "URL", url)
    monkeypatch.setenv("TAVILY_API_KEY", key)
    return search


async def test_react_searches_the_web(
    monkeypatch: pytest.MonkeyPatch, asked: tuple[str, list[JsonValue]]
) -> None:
    url, queries = asked
    search = searching(monkeypatch, url, KEY)
    assert await search.call("web_search", {"query": "highest mountain of France"}) == [FOUND]
    assert queries == [{"query": "highest mountain of France", "max_results": 3}]


async def test_react_says_what_is_wrong_with_its_key(
    monkeypatch: pytest.MonkeyPatch, asked: tuple[str, list[JsonValue]]
) -> None:
    url, queries = asked
    with pytest.raises(ToolError, match="TAVILY_API_KEY is not set"):
        _ = await searching(monkeypatch, url, "").call("web_search", {"query": "q"})
    with pytest.raises(ToolError, match="401") as refused:
        _ = await searching(monkeypatch, url, "wrong").call("web_search", {"query": "q"})
    assert "wrong" not in str(refused.value)
    assert queries == []


@pytest.mark.parametrize("said", ["jane", "Sorry, it's JANE.", "jane, yes jane"])
async def test_the_order_desk_signs_a_customer_in_with_their_own_orders(said: str) -> None:
    signed = obj(await tools_of("order-desk")["sign_in"].call("sign_in", {"said": said}))
    assert (signed["ok"], signed["name"]) == (True, "Jane Doe")
    orders = signed["orders"]
    assert isinstance(orders, list)
    assert [obj(order)["order"] for order in orders] == ["TR13845", "TR29384"]


@pytest.mark.parametrize("said", ["", "I'm nobody", "janet", "jane or john"])
async def test_the_order_desk_signs_nobody_else_in(said: str) -> None:
    signed = obj(await tools_of("order-desk")["sign_in"].call("sign_in", {"said": said}))
    assert signed == {"ok": False, "username": "", "name": "", "orders": []}


@pytest.mark.parametrize(
    ("username", "said", "answer"),
    [
        ("jane", "RETURN tr29384", "Return R-TR29384 started for the bed frame"),
        ("jane", "RETURN TR13845", "TR13845 is shipped: it can be returned once it is delivered."),
        ("jane", "RETURN TR14234, for john", "jane has no order TR14234."),
        ("", "RETURN TR14234", " has no order TR14234."),
        ("jane", "RETURN TR29384 or TR13845", "One order at a time, please: which one is it?"),
        ("jane", "RETURN it", "One order at a time, please: which one is it?"),
    ],
)
async def test_the_order_desk_returns_a_customer_s_own_delivered_orders(
    username: str, said: str, answer: str
) -> None:
    tool = tools_of("order-desk")["start_return"]
    given = {"username": username, "said": said, "handled": "none yet"}
    assert str(await tool.call("start_return", {**given})).startswith(answer)


@pytest.mark.parametrize(
    ("username", "days", "ok", "answer"),
    [
        (" Jane", 4, True, "HR allows from 1 to 4 remote days: 4 is allowed."),
        ("jane", 5, False, "HR allows from 1 to 4 remote days: 5 is not allowed."),
        ("john", 10, True, "R&D allows from 1 to 10 remote days: 10 is allowed."),
        ("john", 0, False, "R&D allows from 1 to 10 remote days: 0 is not allowed."),
        ("nobody", 1, False, "There is no employee with the username 'nobody'."),
    ],
)
async def test_remote_work_is_held_to_the_department_s_limit(
    username: str, days: int, *, ok: bool, answer: str
) -> None:
    tool = tools_of("remote-work")["check_request"]
    checked = obj(await tool.call("check_request", {"username": username, "days": days}))
    assert (checked["ok"], checked["answer"]) == (ok, answer)


async def test_remote_work_writes_to_the_employee_s_own_manager() -> None:
    args = {"username": "john", "subject": "Remote\nTo: boss@example.com", "body": "Dear Richard,"}
    email = await tools_of("remote-work")["make_email"].call("make_email", args)
    assert str(email).split("\n") == [
        "From: John Doe <john@example.com>",
        "To: Richard Roe <richard.roe@example.com>",
        "Subject: Remote To: boss@example.com",
        "",
        "Dear Richard,",
    ]


RECORD = {
    "url": "https://arxiv.org/abs/2103.06732",
    "titles": [{"title": "Swarm Robots in Agriculture"}],
    "dates": [
        {"date": "2021-04-02T10:00:00Z", "dateType": "Submitted"},
        {"date": "2021-03-11T13:00:00Z", "dateType": "Submitted"},
        {"date": "2021-03", "dateType": "Available"},
    ],
    "descriptions": [
        {"description": "12 pages", "descriptionType": "Other"},
        {"description": "Many small tractors.", "descriptionType": "Abstract"},
    ],
}


async def test_research_ideas_search_arxiv_s_papers(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[dict[str, str]] = []

    async def answer(request: web.Request) -> web.Response:
        await asyncio.sleep(0)
        asked.append(dict(request.query))
        return web.json_response({"data": [{"id": "x", "attributes": RECORD}], "meta": {}})

    app = web.Application()
    _ = app.router.add_get("/dois", answer)
    search = tools_of("research-ideas")["search_papers"]
    assert isinstance(search, FunctionTool)
    async with TestServer(app) as server:
        monkeypatch.setattr(
            sys.modules[search.function.__module__], "URL", str(server.make_url("/dois"))
        )
        found = await search.call("search_papers", {"words": "Swarm robots", "sort": "newest"})
        _ = await search.call("search_papers", {"words": 'x") OR (y', "max_results": 1})
    assert found == [
        {
            "title": "Swarm Robots in Agriculture",
            "published": "2021-03-11",
            "link": "https://arxiv.org/abs/2103.06732",
            "abstract": "Many small tractors.",
        }
    ]
    newest, odd = asked
    assert newest == {
        "query": (
            "(titles.title:(swarm OR swarms) OR descriptions.description:(swarm OR swarms)) AND "
            "(titles.title:(robots OR robot) OR descriptions.description:(robots OR robot))"
        ),
        "client-id": "arxiv.content",
        "sort": "-created",
        "page[size]": "5",
    }
    # Only words are asked for, whatever the model writes between them.
    assert odd["query"].count('"') == 0
    assert (odd["sort"], odd["page[size]"]) == ("relevance", "1")


async def test_research_ideas_say_when_the_search_does_not_answer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    done = asyncio.Event()

    async def never(_request: web.Request) -> web.Response:
        _ = await done.wait()
        return web.Response()

    app = web.Application()
    _ = app.router.add_get("/dois", never)
    search = tools_of("research-ideas")["search_papers"]
    assert isinstance(search, FunctionTool)
    module = sys.modules[search.function.__module__]
    async with TestServer(app) as server:
        monkeypatch.setattr(module, "URL", str(server.make_url("/dois")))
        monkeypatch.setattr(module, "TIMEOUT", ClientTimeout(total=0.05))
        with pytest.raises(ToolError, match="not answering: try again in a few minutes"):
            _ = await search.call("search_papers", {"words": "swarm"})
        done.set()


ATHENS = [
    {
        "name": "Athens",
        "latitude": 37.98,
        "longitude": 23.73,
        "admin1": "Attica",
        "country": "Greece",
    },
    {"name": "Athens", "latitude": 33.96, "longitude": -83.38, "country": "United States"},
]
DAILY = {
    "time": ["2026-07-20", "2026-07-21", "2026-01-05"],
    "weather_code": [2, 96, 73],
    "temperature_2m_max": [34.9, 35, -2],
    "temperature_2m_min": [22, 24, -10],
    "precipitation_probability_max": [0, 80, None],
    "wind_gusts_10m_max": [59.9, 20, 60],
}


@pytest.fixture(name="weather")
async def open_meteo(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[tuple[Toolset, list[str]]]:
    """The weather tool with a stand-in for Open-Meteo, and where it asked for a forecast of."""
    asked: list[str] = []

    async def places(request: web.Request) -> web.Response:
        await asyncio.sleep(0)
        # With nothing found, the answer has no results at all.
        return web.json_response({"results": ATHENS} if request.query["name"] == "athens" else {})

    async def forecast(request: web.Request) -> web.Response:
        await asyncio.sleep(0)
        asked.append(f"{request.query['latitude']} for {request.query['forecast_days']}")
        if request.query["forecast_days"] == "99":
            return web.json_response({"error": True, "reason": "out of range"}, status=400)
        if request.query["forecast_days"] == "98":
            return web.json_response({"daily": {"time": DAILY["time"]}})
        return web.json_response({"daily": DAILY})

    app = web.Application()
    _ = app.router.add_get("/places", places)
    _ = app.router.add_get("/forecast", forecast)
    tool = tools_of("weather-tips")["get_forecast"]
    assert isinstance(tool, FunctionTool)
    module = sys.modules[tool.function.__module__]
    async with TestServer(app) as server:
        monkeypatch.setattr(module, "PLACES", str(server.make_url("/places")))
        monkeypatch.setattr(module, "FORECAST", str(server.make_url("/forecast")))
        yield tool, asked


async def test_the_weather_says_which_days_to_be_careful_of(
    weather: tuple[Toolset, list[str]],
) -> None:
    tool, asked = weather
    found = obj(await tool.call("get_forecast", {"place": "Athens", "days": 3}))
    assert (found["place"], found["careful"]) == ("Athens, Attica, Greece", True)
    days = found["days"]
    assert isinstance(days, list)
    assert [(obj(day)["day"], obj(day)["sky"], obj(day)["warnings"]) for day in days] == [
        ("Monday 20 July", "partly cloudy", []),
        ("Tuesday 21 July", "thunderstorm", ["thunderstorm", "extreme heat"]),
        ("Monday 05 January", "snow", ["extreme cold", "strong wind"]),
    ]
    assert obj(days[2])["rain_chance"] is None
    assert asked == ["37.98 for 3"]


async def test_the_weather_finds_the_place_in_the_country_given(
    weather: tuple[Toolset, list[str]],
) -> None:
    tool, asked = weather
    found = obj(await tool.call("get_forecast", {"place": " athens, united states", "days": 1}))
    assert found["place"] == "Athens, United States"
    assert asked == ["33.96 for 1"]


@pytest.mark.parametrize(
    ("place", "days", "problem"),
    [
        ("Atlantis", 1, "no place called 'Atlantis' was found"),
        ("Athens, France", 1, "no place called 'Athens, France' was found"),
        ("Athens", 98, "the weather service gave a forecast with parts missing"),
        ("Athens", 99, "the weather service did not answer (ClientResponseError)"),
    ],
)
async def test_the_weather_says_why_there_is_no_forecast(
    weather: tuple[Toolset, list[str]], place: str, days: int, problem: str
) -> None:
    found = await weather[0].call("get_forecast", {"place": place, "days": days})
    assert found == {"place": place, "careful": False, "days": [], "problem": problem}


Wikipedia = tuple[dict[str, Toolset], ModuleType, list[str]]
TURING = "Alan Turing.\n\n== Life ==\nBorn.\n=== School ===\nSums.\n== Death ==\nIn 1954."
PAGES = {
    "Alan Turing": {"title": "Alan Turing", "fullurl": "https://en.example.org/Alan_Turing"},
    "Nobody": {"title": "Nobody", "missing": True, "fullurl": "https://en.example.org/Nobody"},
}


@pytest.fixture(name="wikipedia")
async def wikipedia_stand_in(
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[tuple[dict[str, Toolset], ModuleType, list[str]]]:
    """The assistant's tools with a stand-in for Wikipedia, their module, and who asked it."""
    agents: list[str] = []

    async def answer(request: web.Request) -> web.Response:
        await asyncio.sleep(0)
        agents.append(request.headers["User-Agent"])
        if "titles" in request.query:
            page = {"extract": TURING, **PAGES[request.query["titles"]]}
            return web.json_response({"query": {"pages": [page]}})
        if request.query["gsrsearch"] == "nothing":
            return web.json_response({"batchcomplete": True})
        found = [
            {"title": title, "index": index, "fullurl": f"https://example.org/{title}"}
            for title, index in (("Second", 2), ("First", 1))
        ]
        return web.json_response({"query": {"pages": [{**p, "extract": "x" * 900} for p in found]}})

    app = web.Application()
    _ = app.router.add_get("/{language}/api", answer)
    tools = tools_of("ask-wikipedia")
    search = tools["search_wikipedia"]
    assert isinstance(search, FunctionTool)
    module = sys.modules[search.function.__module__]
    async with TestServer(app) as server:
        monkeypatch.setattr(module, "URL", f"{server.make_url('/')}{{language}}/api")
        yield tools, module, agents


async def test_wikipedia_is_searched_best_first(wikipedia: Wikipedia) -> None:
    tools, _, agents = wikipedia
    search = tools["search_wikipedia"]
    assert await search.call("search_wikipedia", {"words": "turing", "language": "el"}) == [
        {"title": title, "url": f"https://example.org/{title}", "introduction": "x" * 600}
        for title in ("First", "Second")
    ]
    assert await search.call("search_wikipedia", {"words": "nothing"}) == []
    assert agents == ["flow-example/1.0"] * 2
    with pytest.raises(ToolError, match=r"'evil\.example/' is not a language's code"):
        _ = await search.call("search_wikipedia", {"words": "x", "language": "evil.example/"})


async def test_wikipedia_s_pages_are_read_whole_or_by_section(
    wikipedia: Wikipedia, monkeypatch: pytest.MonkeyPatch
) -> None:
    tools, module, _ = wikipedia

    async def read(**args: JsonValue) -> dict[str, JsonValue]:
        return obj(await tools["read_page"].call("read_page", {"title": "Alan Turing", **args}))

    whole = await read()
    assert (whole["text"], whole["cut"], whole["sections"]) == (TURING, False, [])
    life = await read(section=" life")
    assert life["text"] == "== Life ==\nBorn.\n=== School ===\nSums.\n"
    assert (await read(section="Death"))["text"] == "== Death ==\nIn 1954."
    monkeypatch.setattr(module, "TEXT", 12)
    long = await read()
    assert (long["text"], long["cut"]) == ("Alan Turing.", True)
    assert long["sections"] == ["Life", "School", "Death"]


@pytest.mark.parametrize(
    ("args", "problem"),
    [
        ({"title": "Nobody"}, "there is no page 'Nobody' in the Wikipedia of 'en': search for it"),
        (
            {"title": "Alan Turing", "section": "Pets"},
            "it has no section 'Pets', only: Life, School, Death",
        ),
    ],
)
async def test_wikipedia_says_what_there_is_to_read(
    wikipedia: Wikipedia, args: dict[str, JsonValue], problem: str
) -> None:
    with pytest.raises(ToolError, match=problem):
        _ = await wikipedia[0]["read_page"].call("read_page", args)


@pytest.fixture(name="press")
async def press_stand_in(
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[tuple[Toolset, dict[str, JsonValue], list[dt.date]]]:
    """The morning paper's tool on a stand-in for Wikipedia, what that answers, the days asked."""
    feed: dict[str, JsonValue] = {}
    asked: list[dt.date] = []

    async def answer(request: web.Request) -> web.Response:
        await asyncio.sleep(0)
        day = dt.date.fromisoformat(request.match_info["day"])
        asked.append(day)
        if "out" in feed:
            raise web.HTTPServiceUnavailable
        if "stories" not in feed:
            return web.json_response(feed)
        ago = cast("list[int | None]", feed["stories"])
        link = {"extract": "Behind it.", "content_urls": {"desktop": {"page": "https://e.org/1"}}}
        bare = {"content_urls": {"desktop": {"page": "https://e.org/2"}}}
        news = [{"story": _added(day, days), "links": [link, bare]} for days in ago]
        event = {"year": 1928, "text": "A premiere."}
        return web.json_response({"news": news, "onthisday": [event]})

    app = web.Application()
    _ = app.router.add_get("/{day}", answer)
    press = tools_of("morning-paper")["get_news"]
    assert isinstance(press, FunctionTool)
    module = sys.modules[press.function.__module__]
    async with TestServer(app) as server:
        monkeypatch.setattr(module, "URL", f"{server.make_url('/')}{{day:%Y-%m-%d}}")
        yield press, feed, asked


def _added(day: dt.date, ago: int | None) -> str:
    """A story as Wikipedia writes it, added ``ago`` days before ``day``, or not saying when."""
    added = None if ago is None else day - dt.timedelta(days=ago)
    said = "" if added is None else f"<!--{added:%b} {added.day}-->"
    return f'{said}<b id="m"><a href="./It">Something</a></b> happens \n&amp; ends.'


async def test_the_press_says_which_stories_are_new(
    press: tuple[Toolset, dict[str, JsonValue], list[dt.date]],
) -> None:
    get_news, feed, asked = press
    feed["stories"] = [0, 1, 2, None]
    news = obj(await get_news.call("get_news", {}))
    day = asked[0]
    story = {
        "story": "Something happens & ends.",
        "background": ["Behind it."],
        "link": "https://e.org/1",
    }
    assert news == {
        "ready": True,
        "day": f"{day:%A} {day.day} {day:%B %Y}",
        "stories": [{**story, "new": new} for new in (True, True, False, True)],
        "on_this_day": ["1928: A premiere."],
    }


@pytest.mark.parametrize(
    ("answer", "problem"),
    [
        ({}, "Wikipedia has no news today"),
        ({"news": "None."}, "Wikipedia gave the news in a form not known here"),
        ({"out": True}, "Wikipedia did not answer (ClientResponseError)"),
    ],
)
async def test_the_press_says_why_there_is_no_news(
    press: tuple[Toolset, dict[str, JsonValue], list[dt.date]],
    answer: dict[str, JsonValue],
    problem: str,
) -> None:
    get_news, feed, _ = press
    feed.update(answer)
    news = obj(await get_news.call("get_news", {}))
    assert (news["ready"], news["stories"]) == (False, [])
    assert news["problem"] == problem


@pytest.fixture(name="shop")
def purchase_tools() -> dict[str, Toolset]:
    """The purchase requests' tools, by name."""
    return tools_of("purchases")


def order_of(**quantities: int) -> JsonValue:
    """An order, as the clerk fills it in."""
    return [{"item": item, "quantity": quantity} for item, quantity in quantities.items()]


async def test_the_shop_says_what_it_sells(shop: dict[str, Toolset]) -> None:
    listed = str(await shop["catalogue"].call("catalogue", {}))
    assert "- paper: Printer paper, 5 reams, 24 euros" in listed.splitlines()


@pytest.mark.parametrize(
    ("order", "total", "costly"),
    [({}, 0, False), ({"lamp": 2, "paper": 1}, 94, False), ({"headset": 2}, 118, True)],
)
async def test_the_till_says_what_must_be_approved(
    shop: dict[str, Toolset], order: dict[str, int], total: int, *, costly: bool
) -> None:
    priced = obj(await shop["quote"].call("quote", {"items": order_of(**order)}))
    assert (priced["problem"], priced["total"], priced["costly"]) == ("", total, costly)


@pytest.mark.parametrize(
    ("order", "problem"),
    [
        ({"paper": 1, "yacht": 1}, "not in the catalogue: yacht"),
        ({"paper": 0}, "a quantity is 1 or more"),
        ({"laptop": 1, "paper": -50}, "a quantity is 1 or more"),
    ],
)
async def test_the_till_says_what_it_cannot_price(
    shop: dict[str, Toolset], order: dict[str, int], problem: str
) -> None:
    priced = obj(await shop["quote"].call("quote", {"items": order_of(**order)}))
    assert priced == {"problem": problem, "lines": "", "total": 0, "costly": False}


@pytest.mark.parametrize(
    ("order", "answer", "status"),
    [
        ({"pens": 1}, "", "ordered"),
        ({"laptop": 1}, "approve", "ordered"),
        ({"laptop": 1}, "decline", "declined"),
        ({"laptop": 1}, "", "declined"),  # nobody was asked: it is not placed
        ({"laptop": 1}, "I approve of laptops", "declined"),
        ({}, "approve", "nothing to order"),
        ({"yacht": 1}, "approve", "nothing to order"),
    ],
)
async def test_a_costly_order_is_placed_only_when_approved(
    shop: dict[str, Toolset], order: dict[str, int], answer: str, status: str
) -> None:
    asked: dict[str, JsonValue] = {"items": order_of(**order), "answer": answer, "note": "So."}
    settled = obj(await shop["settle"].call("settle", asked))
    assert (settled["status"], settled["note"]) == (status, "So.")
    assert str(settled["order"]).startswith("PO-") is (status == "ordered")
