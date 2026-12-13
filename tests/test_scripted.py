# SPDX-License-Identifier: Apache-2.0
"""wactorz's fake provider answers a turn that is offered tools, in a run here and on an agent."""

import json
from pathlib import Path

from wactorz.agents.llm.providers.fake import DEFAULT_REPLY

import waldiez
from tests.conftest import put, read
from tests.test_agent import REVIEW, built, call
from tests.test_native import Recording
from waldiez.agent.scripted import answering_tools


def offering(folder: Path) -> Path:
    """The review flow in ``folder``, its writer offered a tool and its critic a handoff."""
    raw = read(REVIEW)
    put(raw, "tools", {"count": {"kind": "module", "ref": "tools:count"}})
    put(raw, "participants.writer.tools", ["count"])
    put(raw, "participants.critic.handoffs", {"to": ["writer"]})
    _ = (folder / "tools.py").write_text("def count(t: str) -> int:\n    return 1\n", "utf-8")
    flow = folder / "review.waldiez"
    _ = flow.write_text(json.dumps(raw), "utf-8")
    return flow


async def test_a_run_here_answers_turns_offered_tools(tmp_path: Path) -> None:
    outcome = await waldiez.run(offering(tmp_path), "hi", llm="fake", show=False)
    assert outcome.failure is None
    assert outcome.output == {"id": None, "text": DEFAULT_REPLY}


async def test_an_agent_s_run_does_too(tmp_path: Path) -> None:
    agent = built(waldiez.build(offering(tmp_path)))
    assert await call(agent, {"id": "d-7", "text": "a draft"}) == {"id": "d-7", "text": "v2"}


def test_any_other_provider_is_left_as_it_is() -> None:
    other = Recording(["hi"])
    assert answering_tools(other) is other
    assert answering_tools(None) is None
