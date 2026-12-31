# SPDX-License-Identifier: Apache-2.0
"""``waldiez edit``: the editor on this machine, for the flows in one folder.

`server` is the web server (the page and the folder's files, behind a token),
`files` the folder itself, `stdio` the same for an editor with files of its own.
`start` serves a folder on a loopback address and says where.
"""

import secrets
from dataclasses import dataclass
from typing import cast

from aiohttp import web

from waldiez.guest import STOP_S

from .files import Folder, FolderError
from .server import Editing, editing_of, make_app

#: Where the server listens: this machine only.
HOST = "127.0.0.1"
#: Where it listens in a container, whose published ports do not reach its loopback. What it
#: answers stays the same: a page opened at a loopback address, with the token.
EVERY_INTERFACE = "0.0.0.0"  # noqa: S104  # asked for with --in-container


@dataclass(frozen=True)
class Started:
    """A server that is up: how to stop it, and the address to open."""

    runner: web.AppRunner
    url: str
    #: One that leads there once, for a browser started with it (`Opening`).
    once: str


def new_token() -> str:
    """A token no one can guess, for one server's address."""
    return secrets.token_urlsafe(24)


async def start(editing: Editing, port: int = 0, host: str = HOST) -> Started:
    """Serve ``editing`` on ``port`` (0: any free one); the address carries its token."""
    # Its sockets are closed as it stops: what may still take this long is a wactorz stopping.
    runner = web.AppRunner(make_app(editing), access_log=None, shutdown_timeout=STOP_S)
    await runner.setup()
    site = web.TCPSite(runner, host, port)
    await site.start()
    bound = cast("int", runner.addresses[0][1])  # an IP socket's name is (host, port, ...)
    base = f"http://{HOST}:{bound}"
    return Started(runner, f"{base}/?token={editing.token}", f"{base}/?open={editing.opening.code}")


__all__ = [
    "EVERY_INTERFACE",
    "HOST",
    "Editing",
    "Folder",
    "FolderError",
    "Started",
    "editing_of",
    "new_token",
    "start",
]
