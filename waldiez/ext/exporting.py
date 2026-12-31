# SPDX-License-Identifier: Apache-2.0
"""The dashboard tab's Export: a document as the agent folder wactorz starts, zipped.

``POST {EXPORT_ROUTE}`` with the document. The tab has no folder, so a flow with
module tools is refused before anything is looked at: their files are beside
the flow, wherever that is, and a document sent here never has this process
import a module it names.
"""

import asyncio
import tempfile
from pathlib import Path

from aiohttp import web

from waldiez.export import ExportError, zipped
from waldiez.flow import FlowError, load
from waldiez.flow.model import ModuleTool

from .agents import body_of, refused

#: Where the tab's editor asks for a flow's folder.
EXPORT_ROUTE = "/api/waldiez/export"


async def export_handler(request: web.Request) -> web.Response:
    """The document's folder, zipped (`waldiez.export.Zipped.to_json`), or why not (422)."""
    try:
        document = await body_of(request)
    except web.HTTPRequestEntityTooLarge as large:
        told = "the flow is larger than the dashboard takes: export it with `waldiez export`"
        return refused(large.status, ValueError(told))
    try:
        flow = load(document).flow
        beside = [tid for tid, tool in flow.tools.items() if isinstance(tool, ModuleTool)]
        if beside != []:
            raise ExportError.files_beside(beside)
        with tempfile.TemporaryDirectory() as nothing:
            made = await asyncio.to_thread(zipped, document, origin=Path(nothing))
    except (FlowError, ExportError) as problem:
        return refused(422, problem)
    return web.json_response(made.to_json())


__all__ = ["EXPORT_ROUTE", "export_handler"]
