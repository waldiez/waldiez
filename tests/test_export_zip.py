# SPDX-License-Identifier: Apache-2.0
"""A flow's folder as one file (`waldiez.export.zipped`), and the routes pages ask for it."""

import base64
import io
import zipfile
from http import HTTPStatus
from pathlib import Path
from typing import TYPE_CHECKING, cast

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from tests.conftest import put, read
from tests.test_agent import REVIEW
from tests.test_edit_server import KEY, editing
from waldiez.edit.server import make_app
from waldiez.export import export, zipped
from waldiez.ext import EXPORT_ROUTE, setup
from waldiez.flow.model import JsonObject

if TYPE_CHECKING:
    from pydantic import JsonValue

NOT_A_FLOW = "the body is a flow, as JSON"


def with_tools(folder: Path) -> JsonObject:
    """The review flow with a module tool, whose file is written in ``folder``."""
    raw = read(REVIEW)
    put(raw, "tools", {"count": {"kind": "module", "ref": "helpers.text:count"}})
    put(raw, "participants.writer.tools", ["count"])
    package = folder / "helpers"
    package.mkdir()
    _ = (package / "__init__.py").write_text("", "utf-8")
    _ = (package / "text.py").write_text("def count(t: str) -> int:\n    return 1\n", "utf-8")
    return raw


def names_in(folder: Path) -> list[str]:
    return sorted(path.name for path in folder.iterdir())


def files_in(content: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


def files_of(answer: JsonObject) -> dict[str, bytes]:
    return files_in(base64.b64decode(str(answer["zip"]), validate=True))


def test_the_zip_holds_what_export_writes_under_the_agents_name(tmp_path: Path) -> None:
    raw = with_tools(tmp_path)
    made = zipped(raw, origin=tmp_path)
    assert (made.file, made.warnings) == ("draft-review.zip", [])
    folder = export(raw, tmp_path / "out", origin=tmp_path, agent=True).folder
    written = {
        f"draft-review/{path.relative_to(folder).as_posix()}": path.read_bytes()
        for path in folder.rglob("*")
        if path.is_file()
    }
    assert files_in(made.content) == written
    assert {"draft-review/.env.example", "draft-review/helpers/text.py"} <= written.keys()


async def test_the_editor_exports_a_document_with_the_tools_of_its_folder(tmp_path: Path) -> None:
    raw = with_tools(tmp_path)
    async with TestClient(TestServer(make_app(editing(tmp_path)))) as client:
        assert (await client.post("/api/export", json=raw)).status == HTTPStatus.FORBIDDEN
        done = await client.post("/api/export", json=raw, headers=KEY)
        assert done.status == HTTPStatus.OK
        answer = cast("JsonObject", await done.json())
        assert (answer["file"], answer["warnings"]) == ("draft-review.zip", [])
        assert "draft-review/helpers/text.py" in files_of(answer)
        put(raw, "tools.count.ref", "gone:count")
        refused = await client.post("/api/export", json=raw, headers=KEY)
        assert refused.status == HTTPStatus.UNPROCESSABLE_ENTITY
        assert "gone.py, which is not in" in await refused.text()
        unflowed = await client.post("/api/export", json={"schema": 1}, headers=KEY)
        assert unflowed.status == HTTPStatus.UNPROCESSABLE_ENTITY
        for body in ("{", "[]"):
            bad = await client.post("/api/export", data=body, headers=KEY)
            assert (bad.status, await bad.text()) == (HTTPStatus.BAD_REQUEST, NOT_A_FLOW)
    assert names_in(tmp_path) == ["helpers"]  # nothing is left


async def test_the_tab_exports_a_document_but_for_files_it_does_not_have(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    raw = with_tools(tmp_path)
    monkeypatch.chdir(tmp_path)  # a module of that name, where wactorz runs: not the flow's
    app = web.Application()
    setup(app)
    async with TestClient(TestServer(app)) as client:
        done = await client.post(EXPORT_ROUTE, json=read(REVIEW))
        assert done.status == HTTPStatus.OK
        assert "draft-review/draft_review.py" in files_of(cast("JsonObject", await done.json()))
        refused = await client.post(EXPORT_ROUTE, json=raw)
        assert refused.status == HTTPStatus.UNPROCESSABLE_ENTITY
        said = cast("dict[str, JsonValue]", await refused.json())["error"]
        assert str(said).startswith("its tools count are Python files beside the flow")
        unflowed = await client.post(EXPORT_ROUTE, json={"schema": 1})
        assert unflowed.status == HTTPStatus.UNPROCESSABLE_ENTITY
        large = await client.post(EXPORT_ROUTE, data=io.BytesIO(b" " * (2 * 1024 * 1024)))
        assert large.status == HTTPStatus.REQUEST_ENTITY_TOO_LARGE
        assert "`waldiez export`" in str(cast("JsonObject", await large.json())["error"])
