# SPDX-License-Identifier: Apache-2.0
"""The web server ``waldiez edit`` starts: the page, and the folder's files behind a token.

It answers only on a loopback address, and only to requests that name one as
their host (so a site whose name is made to point at this machine is refused).
The page is served to anyone who reaches it; every ``/api`` route also wants
the token the address carries, sent back in the ``X-Waldiez-Token`` header,
which a page from elsewhere cannot send without asking first, and nothing here
answers that asking. A request that says where it comes from must come from
this server's own page.

Routes:

- ``GET /``: the page (`STATIC`, built from ``frontend/edit``). With ``?open=``, the code
  the browser is started with, it leads to the page's address, once (`waldiez.edit.opening`).
- ``GET /api/state``: the folder's name, its flow files, the one opened (perhaps
  not written yet), and the policy a flow runner here would judge by
  (``WALDIEZ_*``, the defaults where unset), or why it cannot be read.
- ``GET /api/files/{name}``: a file's text. ``PUT``: its text written, whole;
  with ``?new=1`` only if no file has the name.
- ``GET /api/tools``: this machine's tool catalog (`waldiez.tools.catalog`), which
  runs here and on a wactorz started here both take tools from; kept for a while,
  as listing it connects to every named server; ``?refresh=1`` lists it again.
- ``POST /api/export``: the document in the body, as the editor has it, exported as
  ``waldiez export`` would from this folder, and zipped (`waldiez.export.zipped`).
- ``GET /api/run``: the WebSocket the page runs flows over (`waldiez.edit.runs`).
  A browser cannot give a WebSocket a header, so this route alone takes the
  token as ``?token=``.
"""

import hmac
import os
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from aiohttp import web

from waldiez.export import ExportError, zipped
from waldiez.flow import FlowError
from waldiez.flow.policy import policy_state
from waldiez.flow.values import strict_json
from waldiez.launch import Launch
from waldiez.tools.catalog import CachedCatalog, catalog

from .files import (
    ChangedError,
    DiskError,
    Folder,
    FolderError,
    NameTakenError,
    NoSuchFileError,
    version_of,
)
from .opening import Opening, opened_by_us
from .runs import SOCKETS, close_sockets, run_socket

#: The page, as ``make build`` writes it into the package.
STATIC = Path(__file__).parent / "static"
#: The header the token comes back in.
TOKEN_HEADER = "X-Waldiez-Token"  # noqa: S105  # a header's name, not a secret
#: The run socket's route.
RUN_ROUTE = "/api/run"
#: The largest flow taken, in bytes: aiohttp's own limit, 1 MiB, refuses to save a long one.
LARGEST = 16 * 1024 * 1024
#: The names a loopback address goes by.
LOOPBACK = frozenset({"127.0.0.1", "localhost", "::1"})

Handler = Callable[[web.Request], Awaitable[web.StreamResponse]]


@dataclass(frozen=True)
class Editing:
    """What the server serves: the folder, the file opened in it, and how it is guarded."""

    folder: Folder
    #: The name of the file to open first, which may not be written yet; None: none.
    opened: str | None
    token: str
    #: The settings a flow runner here reads (``WALDIEZ_*``).
    environ: Mapping[str, str]
    static: Path = STATIC
    #: How runs start: its model for both, its settings for a wactorz started for one.
    launch: Launch = field(default_factory=Launch)
    #: The code that opens the page once.
    opening: Opening = field(default_factory=Opening)
    #: The tool catalog served; None: this machine's, by ``environ``.
    tools: CachedCatalog | None = None


EDITING = web.AppKey("editing", Editing)
TOOLS = web.AppKey("tools", CachedCatalog)


def make_app(editing: Editing) -> web.Application:
    """The server's application for ``editing``."""
    app = web.Application(middlewares=[_guard], client_max_size=LARGEST)
    app[EDITING] = editing
    app[SOCKETS] = set()
    app.on_shutdown.append(close_sockets)
    environ = editing.environ
    app[TOOLS] = (
        CachedCatalog(lambda: catalog(environ=environ)) if editing.tools is None else editing.tools
    )
    _ = app.router.add_get("/", _page)
    _ = app.router.add_get("/api/state", _state)
    _ = app.router.add_get("/api/files/{name}", _read)
    _ = app.router.add_put("/api/files/{name}", _write)
    _ = app.router.add_get("/api/tools", _tools)
    _ = app.router.add_post("/api/export", _export)
    _ = app.router.add_get(RUN_ROUTE, _run)
    assets = editing.static / "assets"
    if assets.is_dir():
        _ = app.router.add_static("/assets", assets)
    return app


def _hostname(netloc: str) -> str:
    hostname = urlsplit(f"//{netloc}").hostname
    return "" if hostname is None else hostname.lower()


@web.middleware
async def _guard(request: web.Request, handler: Handler) -> web.StreamResponse:
    if _hostname(request.host) not in LOOPBACK:
        raise web.HTTPMisdirectedRequest(text="this server answers on a loopback address only")
    origin = request.headers.get("Origin")
    if origin is not None and urlsplit(origin).netloc.lower() != request.host.lower():
        raise web.HTTPForbidden(text="only this server's own page may ask it")
    if request.path.startswith("/api/"):
        given = request.headers.get(TOKEN_HEADER, "")
        if request.path == RUN_ROUTE:
            given = request.query.get("token", "")
        if not hmac.compare_digest(given.encode(), request.app[EDITING].token.encode()):
            raise web.HTTPForbidden(
                text="the token is missing or wrong: open the address waldiez edit printed"
            )
        response = await handler(request)
        response.headers["Cache-Control"] = "no-store"
        return response
    return await handler(request)


async def _page(request: web.Request) -> web.StreamResponse:
    code = request.query.get("open")
    if code is not None:
        editing = request.app[EDITING]
        if not opened_by_us(request) or not editing.opening.take(code):
            raise web.HTTPForbidden(
                text="this address opens the page once: open the one waldiez edit printed"
            )
        page = f"/?token={editing.token}"
        raise web.HTTPSeeOther(page, headers={"Cache-Control": "no-store"})
    index = request.app[EDITING].static / "index.html"
    if not index.is_file():
        raise web.HTTPServiceUnavailable(
            text="the page is not built: run `make build` in the waldiez repository"
        )
    return web.FileResponse(index, headers={"Cache-Control": "no-store"})


async def _state(request: web.Request) -> web.Response:
    editing = request.app[EDITING]
    folder = editing.folder
    state = {
        "folder": folder.root.name if folder.root.name != "" else str(folder.root),
        "files": folder.names(),
        "opened": editing.opened,
        **policy_state(editing.environ),
    }
    return web.json_response(state)


async def _read(request: web.Request) -> web.Response:
    name = request.match_info["name"]
    try:
        text = request.app[EDITING].folder.read(name)
    except FolderError as error:
        raise _refused(error) from None
    etag = _etag(version_of(text.encode("utf-8")))
    return web.Response(text=text, content_type="application/json", headers={"ETag": etag})


async def _write(request: web.Request) -> web.Response:
    name = request.match_info["name"]
    text = await request.text()
    new = request.query.get("new") == "1"
    over = request.headers.get("If-Match")
    try:
        request.app[EDITING].folder.write(
            name, text, new=new, over=None if over is None else over.strip().strip('"')
        )
    except FolderError as error:
        raise _refused(error) from None
    return web.Response(status=204, headers={"ETag": _etag(version_of(text.encode("utf-8")))})


def _etag(version: str) -> str:
    """A version as an ``ETag`` header says it: quoted."""
    return f'"{version}"'


async def _tools(request: web.Request) -> web.Response:
    found = await request.app[TOOLS].get(refresh=request.query.get("refresh") == "1")
    return web.json_response(found.to_json())


async def _export(request: web.Request) -> web.Response:
    try:
        document = strict_json(await request.text())
    except ValueError:
        raise web.HTTPBadRequest(text="the body is a flow, as JSON") from None
    if not isinstance(document, dict):
        raise web.HTTPBadRequest(text="the body is a flow, as JSON")
    try:
        made = zipped(document, origin=request.app[EDITING].folder.root)
    except (FlowError, ExportError) as problem:
        raise web.HTTPUnprocessableEntity(text=str(problem)) from None
    return web.json_response(made.to_json())


async def _run(request: web.Request) -> web.StreamResponse:
    editing = request.app[EDITING]
    return await run_socket(request, editing.folder.root, editing.launch)


def _refused(error: FolderError) -> web.HTTPException:
    if isinstance(error, NoSuchFileError):
        return web.HTTPNotFound(text=str(error))
    if isinstance(error, NameTakenError):
        return web.HTTPConflict(text=str(error))
    if isinstance(error, ChangedError):
        return web.HTTPPreconditionFailed(text=str(error))
    if isinstance(error, DiskError):
        return web.HTTPInternalServerError(text=str(error))
    return web.HTTPBadRequest(text=str(error))


def editing_of(
    path: Path,
    token: str,
    environ: Mapping[str, str] | None = None,
    *,
    launch: Launch | None = None,
) -> Editing:
    """What ``waldiez edit <path>`` serves: a folder, or a file (written or not) in its folder.

    Raises `FolderError` for a path that is neither a folder nor a ``.waldiez``
    file's name in one that exists.
    """
    environ = os.environ if environ is None else environ
    launch = Launch(dict(environ)) if launch is None else launch
    if path.is_dir():
        return Editing(Folder(path), None, token, environ, launch=launch)
    if not path.parent.is_dir():
        raise FolderError.no_folder(path.parent)
    folder = Folder(path.parent)
    _ = folder.path(path.name)  # refuses a name that is not a flow file's in the folder
    return Editing(folder, path.name, token, environ, launch=launch)


__all__ = [
    "EDITING",
    "LOOPBACK",
    "RUN_ROUTE",
    "STATIC",
    "TOKEN_HEADER",
    "Editing",
    "editing_of",
    "make_app",
]
