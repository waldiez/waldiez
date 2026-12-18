# SPDX-License-Identifier: Apache-2.0
"""``{last.*}`` before a conversation's first turn: empty text on every engine, never None."""

import json
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

import waldiez
from tests.conftest import put, read
from tests.test_agent import REVIEW
from waldiez.engine.engines import ENGINES, EngineName

if TYPE_CHECKING:
    from waldiez.flow.model import JsonObject


def opened_by_a_function(folder: Path) -> Path:
    """The review flow, its writer a function given the last turn's text and speaker."""
    raw = read(REVIEW)
    put(raw, "tools", {"echo": {"kind": "module", "ref": "tools:echo"}})
    writer: JsonObject = {
        "kind": "function",
        "name": "writer",
        "description": "Says what it was given.",
        "tool": "echo",
        "args": {"text": "{last.text}", "speaker": "{last.speaker}"},
    }
    put(raw, "participants.writer", writer)
    put(raw, "conversations.review.max_turns", 1)
    echo = "def echo(text: str, speaker: str) -> str:\n    return f'{text!r} by {speaker!r}'\n"
    _ = (folder / "tools.py").write_text(echo, "utf-8")
    flow = folder / "review.waldiez"
    _ = flow.write_text(json.dumps(raw), "utf-8")
    return flow


@pytest.mark.parametrize("engine", ENGINES)
async def test_a_function_opening_a_conversation_reads_empty_text(
    engine: EngineName, tmp_path: Path
) -> None:
    flow = opened_by_a_function(tmp_path)
    outcome = await waldiez.run(flow, "a draft", llm="fake", show=False, engine=engine)
    assert outcome.failure is None
    assert outcome.output == {"id": None, "text": "'' by ''"}
