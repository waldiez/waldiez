# SPDX-License-Identifier: Apache-2.0
"""How the editor's page is opened, and how its sockets close when the server stops."""

import asyncio
import os
from http import HTTPStatus
from pathlib import Path

import pytest
from aiohttp import ClientSession, WSCloseCode, WSMsgType

import waldiez.edit.opening
from tests.conftest import PATIENCE
from waldiez.edit import editing_of, start
from waldiez.edit.opening import Opening, owner_of

LISTED = """  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid
   0: 0100007F:0277 0100007F:1F90 06 00000000:00000000 00:00000000 00000000     0        0 1
   1: 0100007F:0277 0100007F:1F90 01 00000000:00000000 00:00000000 00000000  1000        0 2
"""
THERE, HERE, OWNER = ("127.0.0.1", 0x277), ("127.0.0.1", 8080), 1000


def test_a_code_is_good_once() -> None:
    opening = Opening()
    assert not opening.take("é")
    assert opening.take(opening.code)
    assert not opening.take(opening.code)


def test_the_owner_of_an_open_connection_is_read_as_linux_lists_it() -> None:
    assert owner_of(THERE, HERE, LISTED) == OWNER
    assert owner_of(HERE, THERE, LISTED) is None


@pytest.mark.parametrize("listed", ["another's", "nobody's", "nowhere"])
async def test_only_this_users_browser_opens_it_where_the_system_says_whose_it_is(
    listed: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    owners = {"another's": -1, "nobody's": None}
    connections = tmp_path / "tcp"
    if listed in owners:
        _ = connections.write_text(LISTED, "ascii")
    monkeypatch.setattr(waldiez.edit.opening, "CONNECTIONS", connections)

    def owner(*_: object) -> int | None:
        return owners[listed]

    monkeypatch.setattr(waldiez.edit.opening, "owner_of", owner)
    monkeypatch.setattr(os, "getuid", lambda: OWNER, raising=False)
    started = await start(editing_of(tmp_path, "t", {}))
    try:
        async with (
            ClientSession() as session,
            session.get(started.once, allow_redirects=False) as got,
        ):
            refused = listed == "another's"
            assert got.status == (HTTPStatus.FORBIDDEN if refused else HTTPStatus.SEE_OTHER)
    finally:
        await started.runner.cleanup()


async def test_a_page_left_open_does_not_keep_the_server_from_stopping(tmp_path: Path) -> None:
    started = await start(editing_of(tmp_path, "t", {}))
    address = started.url.replace("/?", "/api/run?")
    async with ClientSession() as session, session.ws_connect(address) as socket:
        async with asyncio.timeout(PATIENCE):
            stopping = asyncio.create_task(started.runner.cleanup())
            said = await socket.receive()
            await stopping
        assert said.type is WSMsgType.CLOSE
        assert socket.close_code == WSCloseCode.GOING_AWAY
