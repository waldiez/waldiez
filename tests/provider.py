# SPDX-License-Identifier: Apache-2.0
"""A model provider on this machine, for exported code run as a program of its own."""

import json
import threading
from collections.abc import Generator
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import TYPE_CHECKING, cast

from typing_extensions import override

from tests.conftest import obj

if TYPE_CHECKING:
    from pydantic import JsonValue

    from waldiez.flow.model import JsonObject


@dataclass
class Provider:
    """An OpenAI-compatible server giving its replies in turn, and what it was asked."""

    replies: "list[JsonObject]"
    asked: "list[JsonObject]" = field(default_factory=list["JsonObject"])
    url: str = ""


def serving() -> Generator[Provider]:
    """A provider answering while the caller goes on: a fixture's body."""
    kept = Provider([])

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            body = self.rfile.read(int(self.headers["Content-Length"]))
            kept.asked.append(obj(cast("JsonValue", json.loads(body))))
            message = {"role": "assistant", **kept.replies[len(kept.asked) - 1]}
            choice = {"index": 0, "finish_reason": "stop", "message": message}
            usage = {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}
            reply = {"id": "x", "object": "chat.completion", "created": 1, "model": "m"}
            data = json.dumps({**reply, "choices": [choice], "usage": usage}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            _ = self.wfile.write(data)

        @override
        def log_message(self, format: str, *args: object) -> None:
            """Nothing on the terminal."""

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    kept.url = f"http://127.0.0.1:{server.server_port}/v1"
    yield kept
    server.shutdown()
    server.server_close()
