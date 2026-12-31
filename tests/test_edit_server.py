# SPDX-License-Identifier: Apache-2.0
"""`waldiez edit`'s server: the page, the folder's files behind the token, and its guards."""

import io
import json
from collections.abc import AsyncIterator
from http import HTTPStatus
from pathlib import Path
from typing import TYPE_CHECKING, cast

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from waldiez.edit import Editing, Folder, FolderError, editing_of, start
from waldiez.edit.files import version_of
from waldiez.edit.server import TOKEN_HEADER, make_app
from waldiez.tools.catalog import CachedCatalog, Catalog, Entry

if TYPE_CHECKING:
    from pydantic import JsonValue

TOKEN = "secret-token"  # noqa: S105  # a test's own token
KEY = {TOKEN_HEADER: TOKEN}

Client = TestClient[web.Request, web.Application]


def editing(root: Path, *, opened: str | None = None, static: Path | None = None) -> Editing:
    built = Editing(Folder(root), opened, TOKEN, {"WALDIEZ_ALLOWED_ACTORS": "uptime"})
    return built if static is None else Editing(built.folder, opened, TOKEN, built.environ, static)


@pytest.fixture
async def client(tmp_path: Path) -> AsyncIterator[Client]:
    static = tmp_path / "static"
    (static / "assets").mkdir(parents=True)
    _ = (static / "index.html").write_text("<!doctype html><title>edit</title>", "utf-8")
    _ = (static / "assets" / "page.js").write_text("export {};", "utf-8")
    folder = tmp_path / "flows"
    folder.mkdir()
    _ = (folder / "review.waldiez").write_text('{"id": "review"}', "utf-8")
    async with TestClient(
        TestServer(make_app(editing(folder, opened="new.waldiez", static=static)))
    ) as c:
        yield c


async def test_the_state_says_the_folder_its_files_the_one_opened_and_the_policy(
    client: Client,
) -> None:
    response = await client.get("/api/state", headers=KEY)
    assert response.status == HTTPStatus.OK
    assert response.headers["Cache-Control"] == "no-store"
    state = cast("dict[str, JsonValue]", await response.json())
    assert state["folder"] == "flows"
    assert state["files"] == ["review.waldiez"]
    assert state["opened"] == "new.waldiez"
    assert cast("dict[str, JsonValue]", state["policy"])["actor_allowlist"] == ["uptime"]
    assert state["policy_problems"] == []


async def test_a_file_that_is_not_text_is_said_to_be_so(client: Client, tmp_path: Path) -> None:
    _ = (tmp_path / "flows" / "odd.waldiez").write_bytes(b"\xff\xfe{}")
    read = await client.get("/api/files/odd.waldiez", headers=KEY)
    assert read.status == HTTPStatus.BAD_REQUEST
    assert await read.text() == "odd.waldiez is not a flow: it is not text in UTF-8"


async def test_a_long_flow_is_saved_and_one_nested_without_end_refused(client: Client) -> None:
    long = json.dumps({"id": "x" * (2 * 1024 * 1024)})
    put = await client.put("/api/files/review.waldiez", data=io.BytesIO(long.encode()), headers=KEY)
    assert put.status == HTTPStatus.NO_CONTENT
    nested = "[" * 100_000 + "]" * 100_000
    exported = await client.post("/api/export", data=nested, headers=KEY)
    assert exported.status == HTTPStatus.BAD_REQUEST
    saved = await client.put("/api/files/review.waldiez", data=nested, headers=KEY)
    assert saved.status == HTTPStatus.BAD_REQUEST


async def test_files_are_read_written_and_made_new(client: Client) -> None:
    read = await client.get("/api/files/review.waldiez", headers=KEY)
    assert (read.status, await read.text()) == (HTTPStatus.OK, '{"id": "review"}')
    put = await client.put("/api/files/review.waldiez", data='{"id": "r"}', headers=KEY)
    assert put.status == HTTPStatus.NO_CONTENT
    assert (
        await (await client.get("/api/files/review.waldiez", headers=KEY)).text() == '{"id": "r"}'
    )
    made = await client.put("/api/files/new.waldiez?new=1", data="{}", headers=KEY)
    assert made.status == HTTPStatus.NO_CONTENT
    again = await client.put("/api/files/new.waldiez?new=1", data="{}", headers=KEY)
    assert (again.status, await again.text()) == (
        HTTPStatus.CONFLICT,
        "'new.waldiez' is already in this folder",
    )
    # A version: the file's, when read and when written; a write over another is refused.
    versioned = await client.get("/api/files/review.waldiez", headers=KEY)
    assert versioned.headers["ETag"] == '"' + version_of(b'{"id": "r"}') + '"'
    over = {**KEY, "If-Match": versioned.headers["ETag"]}
    put = await client.put("/api/files/review.waldiez", data='{"id": 1}', headers=over)
    assert put.headers["ETag"] == '"' + version_of(b'{"id": 1}') + '"'
    stale = await client.put("/api/files/review.waldiez", data='{"id": 2}', headers=over)
    assert (stale.status, await stale.text()) == (
        HTTPStatus.PRECONDITION_FAILED,
        "review.waldiez was changed outside this page since it was opened",
    )
    anyway = await client.put(
        "/api/files/review.waldiez", data='{"id": 2}', headers={**KEY, "If-Match": "*"}
    )
    assert anyway.status == HTTPStatus.NO_CONTENT
    missing = await client.get("/api/files/gone.waldiez", headers=KEY)
    assert missing.status == HTTPStatus.NOT_FOUND
    bad = await client.put("/api/files/x.json", data="{}", headers=KEY)
    assert (bad.status, await bad.text()) == (
        HTTPStatus.BAD_REQUEST,
        "'x.json' is not a .waldiez file's name in this folder",
    )
    broken = await client.put("/api/files/review.waldiez", data="{", headers=KEY)
    assert broken.status == HTTPStatus.BAD_REQUEST


async def test_what_the_system_refuses_is_said(client: Client, tmp_path: Path) -> None:
    name = "taken.waldiez"
    (tmp_path / "flows" / name).mkdir()  # no system puts a file in a folder's place
    response = await client.put(f"/api/files/{name}", data="{}", headers=KEY)
    assert response.status == HTTPStatus.INTERNAL_SERVER_ERROR
    assert (await response.text()).startswith(f"{name}: ")


async def test_the_api_wants_the_token(client: Client) -> None:
    for headers in [dict[str, str](), {TOKEN_HEADER: "wrong"}]:
        response = await client.get("/api/state", headers=headers)
        assert response.status == HTTPStatus.FORBIDDEN
        assert "the token is missing or wrong" in await response.text()
    # An address is kept in histories and logs: only the socket, which has no headers, reads it.
    response = await client.get(f"/api/state?token={TOKEN}")
    assert response.status == HTTPStatus.FORBIDDEN


async def test_only_a_loopback_host_and_this_page_are_answered(
    client: Client,
) -> None:
    elsewhere = await client.get("/api/state", headers={**KEY, "Host": "attacker.example:80"})
    assert elsewhere.status == HTTPStatus.MISDIRECTED_REQUEST
    port = cast("int", client.port)
    for host in [f"localhost:{port}", f"[::1]:{port}"]:
        assert (
            await client.get("/api/state", headers={**KEY, "Host": host})
        ).status == HTTPStatus.OK
    other = await client.get("/api/state", headers={**KEY, "Origin": "http://attacker.example"})
    assert other.status == HTTPStatus.FORBIDDEN
    own = await client.get("/api/state", headers={**KEY, "Origin": f"http://127.0.0.1:{port}"})
    assert own.status == HTTPStatus.OK


async def test_the_page_and_its_assets_are_served_without_the_token(
    client: Client,
) -> None:
    page = await client.get("/")
    assert page.status == HTTPStatus.OK
    assert "<title>edit</title>" in await page.text()
    assert (await client.get("/assets/page.js")).status == HTTPStatus.OK


async def test_a_page_not_built_says_so(tmp_path: Path) -> None:
    async with TestClient(TestServer(make_app(editing(tmp_path, static=tmp_path / "none")))) as c:
        response = await c.get("/")
        assert response.status == HTTPStatus.SERVICE_UNAVAILABLE
        assert "make build" in await response.text()


async def test_a_policy_that_cannot_be_read_is_said(tmp_path: Path) -> None:
    built = Editing(Folder(tmp_path), None, TOKEN, {"WALDIEZ_MAX_TURNS": "many"})
    async with TestClient(TestServer(make_app(built))) as c:
        state = cast("dict[str, JsonValue]", await (await c.get("/api/state", headers=KEY)).json())
        assert state["policy"] is None
        assert state["policy_problems"] != []


async def test_the_tool_catalog_is_this_machines_kept_until_refreshed(tmp_path: Path) -> None:
    listed: list[int] = []

    async def make() -> Catalog:
        listed.append(1)
        return Catalog([Entry("web.search", "Searches the web.")], [], None)

    built = Editing(Folder(tmp_path), None, TOKEN, {}, tools=CachedCatalog(make))
    async with TestClient(TestServer(make_app(built))) as c:
        found = cast("dict[str, JsonValue]", await (await c.get("/api/tools", headers=KEY)).json())
        assert cast("list[dict[str, JsonValue]]", found["tools"])[0]["name"] == "web.search"
        _ = await c.get("/api/tools", headers=KEY)
        assert len(listed) == 1
        _ = await c.get("/api/tools?refresh=1", headers=KEY)
        assert len(listed) == 2  # noqa: PLR2004  # listed again
        assert (await c.get("/api/tools")).status == HTTPStatus.FORBIDDEN
    # By default, the catalog this machine's settings make: none, so no servers.
    built = Editing(Folder(tmp_path), None, TOKEN, {})
    async with TestClient(TestServer(make_app(built))) as c:
        found = cast("dict[str, JsonValue]", await (await c.get("/api/tools", headers=KEY)).json())
        assert (found["servers"], found["problem"]) == ([], None)


def test_what_is_edited_follows_the_path_given(tmp_path: Path) -> None:
    assert editing_of(tmp_path, TOKEN, {}).opened is None
    named = editing_of(tmp_path / "x.waldiez", TOKEN, {})
    assert (named.folder.root, named.opened) == (tmp_path.resolve(), "x.waldiez")
    assert editing_of(tmp_path, TOKEN).environ is not None
    with pytest.raises(FolderError, match="there is no folder"):
        _ = editing_of(tmp_path / "gone" / "x.waldiez", TOKEN, {})
    with pytest.raises(FolderError, match=r"is not a \.waldiez file's name"):
        _ = editing_of(tmp_path / "x.txt", TOKEN, {})


async def test_started_it_listens_on_loopback_and_says_its_address(tmp_path: Path) -> None:
    started = await start(editing(tmp_path))
    try:
        assert started.url.startswith("http://127.0.0.1:")
        assert started.url.endswith(f"/?token={TOKEN}")
    finally:
        await started.runner.cleanup()
