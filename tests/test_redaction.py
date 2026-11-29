# SPDX-License-Identifier: Apache-2.0
"""What a flow agent puts on the broker is redacted; what its flow makes is not."""

from collections.abc import Mapping
from typing import TYPE_CHECKING

import pytest
from typing_extensions import override
from wactorz.agents.llm.providers.fake import FakeProvider
from wactorz.plugins import plugin_from

import waldiez
from tests.conftest import Published, obj, put, read
from tests.test_agent import REVIEW, Down, built, call
from waldiez.agent import FlowAgent
from waldiez.binding import redacted
from waldiez.engine.native import Message

if TYPE_CHECKING:
    from pydantic import JsonValue

KEY = "sk-ant-api03-abcdefghijklmnopqrstuvwxyz0123456789"


def test_text_and_secret_named_keys_are_redacted_at_any_depth() -> None:
    value: JsonValue = {
        "text": f"use {KEY}",
        "context": {"api_key": "plain", "OPENAI_API_KEY": 7, "max_tokens": 5, "topic": "mail"},
        "turns": [{"said": "password=hunter2 then"}, 3, None, True],
    }
    assert redacted(value) == {
        "text": "use [redacted]",
        "context": {
            "api_key": "[redacted]",
            "OPENAI_API_KEY": "[redacted]",
            "max_tokens": 5,
            "topic": "mail",
        },
        "turns": [{"said": "password=[redacted] then"}, 3, None, True],
    }


async def test_run_events_are_redacted_and_the_output_is_not() -> None:
    raw = read(REVIEW)
    put(raw, "conversations.review.context", {"api_key": "plain", "topic": "mail"})
    script = {
        "Improve": f"v1 with {KEY}",
        "writer: v1": "Good now. APPROVED",
    }
    cls = waldiez.build(raw)
    agent = plugin_from(cls).build(llm_provider=FakeProvider(script=script), mixin=Published)
    assert isinstance(agent, FlowAgent)
    output = await call(agent, {"id": "d-1", "text": "a draft"})
    assert output == {"id": "d-1", "text": f"v1 with {KEY}"}  # the flow's own product
    events = [obj(payload) for _topic, payload in Published.sent]
    assert KEY not in str(events)
    [turn] = [e for e in events if e["event"] == "turn" and e["speaker"] == "writer"]
    assert turn["text"] == "v1 with [redacted]"
    [end] = [e for e in events if e["event"] == "end"]
    assert end["context"] == {"api_key": "[redacted]", "topic": "mail"}


class LeakyError(RuntimeError):
    """A provider's error that quotes the key it was given."""

    def __init__(self) -> None:
        """Quote the key."""
        super().__init__(f"provider refused key {KEY}")


class Leaky(Down):
    """A provider whose every completion fails, quoting its key."""

    @override
    async def complete(
        self, messages: list[Message], system: str = "", **kwargs: float
    ) -> tuple[str, Mapping[str, object]]:
        _ = messages, system, kwargs
        raise LeakyError


async def test_a_broken_runs_error_is_redacted() -> None:
    agent = built(waldiez.build(REVIEW))
    agent.completer = Leaky()
    with pytest.raises(LeakyError):
        _ = await call(agent, {"text": "a draft"})
    done = obj(Published.sent[-1][1])
    assert done["reason"] == "LeakyError: provider refused key [redacted]"
